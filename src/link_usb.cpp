#include <esp_rom_crc.h>

#include "audio.h"
#include "config.h"
#include "model.h"
#include "net.h"
#include "tank.h"
#include "ui.h"
#include "voice.h"

Model model = {};

// Nói chuyện với máy tính. Ưu tiên dây USB, không có dây thì dùng đường Wi-Fi của net.cpp
namespace link_usb {
namespace {
constexpr uint32_t USB_HOLD_MS = 5000;  // máy tính gửi tin mỗi giây, im lâu hơn thế là dây đã rút
bool wireless = false;
uint32_t usbMs = 0, netSession = 0;

size_t ready() { return wireless ? net::available() : max(0, Serial.available()); }
size_t take(uint8_t* dst, size_t n) { return wireless ? net::read(dst, n) : Serial.read(dst, n); }
size_t give(const uint8_t* src, size_t n) { return wireless ? net::write(src, n) : Serial.write(src, n); }

char line[1200];
size_t len = 0;
bool overflow = false;
Job incoming[MAX_JOBS];  // gom đủ gói rồi mới thay, tránh màn hình hiện nửa cũ nửa mới
int inCount = 0, inTotal = 0;
constexpr uint32_t KICK_AFTER_MS = 60;
uint32_t kickMs = 0;  // lúc gửi tin gần nhất, 0 = không còn gì phải đẩy
int inActive = 0, inWaiting = 0, inAgents = 0;

void copy(char* dst, size_t n, const char* src) {
  if (strlcpy(dst, src, n) >= n) {  // cắt trúng giữa ký tự UTF-8 thì bỏ byte thừa
    size_t i = strlen(dst);
    while (i > 0 && (dst[i - 1] & 0xC0) == 0x80) i--;
    if (i > 0 && (dst[i - 1] & 0x80)) i--;
    dst[i] = 0;
  }
}
#define COPY(dst, src) copy(dst, sizeof(dst), src)

bool recAnnounce = false;

// W <từ mẫu> <số mẫu> <crc32 hex>\n rồi PCM thô. Trả lời "W <mẫu cần tiếp theo>": sai thì máy tính gửi lại.
constexpr uint32_t RAW_STALL_MS = 400;
size_t rawFrom = 0, rawBytes = 0, rawGot = 0;  // rawBytes > 0: đang nhận dữ liệu thô
uint32_t rawCrc = 0, rawMs = 0;

void rawReply() {
  char b[24];
  if (audio::saying()) snprintf(b, sizeof(b), "W %u\n", (unsigned)audio::sayReceived());
  else strcpy(b, "W STOP\n");
  rawBytes = 0;
  send(b);
}

void pollRaw() {
  static uint8_t trash[512];
  const bool keep = audio::saying() && rawFrom == audio::sayReceived() && rawFrom + rawBytes / 2 <= audio::SAY_MAX;
  uint8_t* dst = (uint8_t*)(audio::sayBuffer() + rawFrom);
  while (rawGot < rawBytes && ready() > 0) {
    const size_t want = min<size_t>(rawBytes - rawGot, ready());
    const size_t n = keep ? take(dst + rawGot, want) : take(trash, min(want, sizeof(trash)));
    if (!n) break;
    rawGot += n;
    rawMs = millis();
  }
  if (rawGot == rawBytes) {
    if (keep && esp_rom_crc32_le(0, dst, rawBytes) == rawCrc) audio::sayCommit(rawFrom + rawBytes / 2);
    rawReply();
  } else if (millis() - rawMs > RAW_STALL_MS) {
    rawReply();
  }
}

void sendPcm(size_t from, const int16_t* pcm, size_t samples) {
  const uint8_t* p = (const uint8_t*)pcm;
  const size_t bytes = samples * 2;
  Serial.setTxTimeoutMs(200);
  char head[48];
  const int k = snprintf(head, sizeof(head), "CLIP %u %u %08x\n", (unsigned)from, (unsigned)samples, (unsigned)esp_rom_crc32_le(0, p, bytes));
  give((const uint8_t*)head, k);
  for (size_t i = 0; i < bytes;) {
    const size_t w = give(p + i, min<size_t>(1024, bytes - i));
    if (!w) break;
    i += w;
  }
  Serial.setTxTimeoutMs(5);
  send("\n");
}

// Tiếng từ mic luôn mở, cùng dạng CLIP; DEAF = đang tắt hoặc tạm không nghe
void sendOverheard(size_t from) {
  static int16_t* buf = (int16_t*)ps_malloc(audio::MIC_RATE * sizeof(int16_t));
  voice::keepEar();
  if (!buf || !voice::earOpen()) return send("DEAF\n");
  const size_t n = audio::overheard(from, buf, audio::MIC_RATE);
  sendPcm(from, buf, n);
}

// CLIP <từ mẫu> <số mẫu> <crc32 hex>\n rồi PCM 16 bit thô, tối đa 1 giây; sai CRC thì máy tính xin lại
void sendClip(size_t from) {
  size_t samples;
  const int16_t* pcm = audio::clip(samples);
  samples = from < samples ? min<size_t>(samples - from, audio::MIC_RATE) : 0;
  sendPcm(from, pcm + from, samples);
}

void handle(char* s) {
  char* f[12];
  int n = 0;
  f[n++] = s;
  for (char* p = s; *p && n < 12; p++) {
    if (*p == '\t') {
      *p = 0;
      f[n++] = p + 1;
    }
  }
  if (!strcmp(f[0], "PING")) {
    send("HELLO mavis-desk 1\n");
  } else if (!strcmp(f[0], "KEY") && n >= 3) {  // KEY <mã> <khóa hex>: ghép để nối Wi-Fi, chỉ nhận qua dây
    if (!wireless) net::setKey(f[1], f[2]);
  } else if (!strcmp(f[0], "NET")) {  // để kiểm tra từ máy tính
    char b[80];
    snprintf(b, sizeof(b), "NET up=%d paired=%d linked=%d heap=%u block=%u\n", net::up(), net::paired(), net::linked(),
             (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL), (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL));
    send(b);
  } else if (!strcmp(f[0], "REC") && n >= 2) {  // thu mic: REC <giây>, lấy bằng PEEK
    recAnnounce = audio::record(atoi(f[1]));
    send(recAnnounce ? "REC OK\n" : "REC BUSY\n");
  } else if (!strcmp(f[0], "PEEK") && n >= 2) {
    sendClip(strtoul(f[1], nullptr, 10));
  } else if (!strcmp(f[0], "LANG")) {
    if (n >= 2) ui::settings.english = !strcmp(f[1], "en");  // để thử từ máy tính, không lưu
    sendLanguage();
  } else if (!strcmp(f[0], "SET") && n >= 3) {  // SET <âm lượng %> <độ sáng %>, -1 = giữ nguyên. Trả lời mức đang dùng
    ui::setLevels(atoi(f[1]), atoi(f[2]));
    char b[32];
    snprintf(b, sizeof(b), "SET %d %d %d\n", ui::settings.volume, ui::settings.bright * 100 / 255, ui::settings.loud);
    send(b);
  } else if (!strcmp(f[0], "TANK") && n >= 2) {  // hồ cá. 0: thoát, 1: mở, 2: mở và cho ăn, khác: chỉ hỏi
    const int op = atoi(f[1]);
    if (op >= 0 && op <= 2) ui::showTank(op);
    if (op == 2) tank::feed();
    send(ui::tankShown() ? "TANK 1\n" : "TANK 0\n");
  } else if (!strcmp(f[0], "HEAR") && n >= 2) {
    sendOverheard(strtoul(f[1], nullptr, 10));
  } else if (!strcmp(f[0], "CALL") && n >= 2) {  // nghe thấy tên. 0: mở mic nghe câu hỏi; 1: đã có câu hỏi
    ui::goHome();
    send((f[1][0] == '1' ? voice::think() : voice::state() != voice::LISTEN && voice::state() != voice::THINK && voice::start())
             ? "CALL OK\n" : "CALL NO\n");
  } else if (!strcmp(f[0], "NEXT") && n >= 2) {  // hỏi tiếp không gọi tên, xem voice::follow
    voice::follow(atoi(f[1]));
  } else if (!strcmp(f[0], "STATE")) {  // để thử từ máy tính: 0 nghỉ, 1 nghe, 2 nghĩ, 3 trả lời
    char b[16];
    snprintf(b, sizeof(b), "STATE %d\n", voice::state());
    send(b);
  } else if (!strcmp(f[0], "TALK")) {  // như chạm linh vật, để thử từ máy tính
    if (voice::state() == voice::LISTEN || voice::state() == voice::THINK || !voice::start()) send("TALK BUSY\n");
  } else if (!strcmp(f[0], "STOP")) {
    voice::stopMic();
  } else if (!strcmp(f[0], "V") && n >= 4) {
    voice::answer(f[1][0] == '1', f[2], f[3]);
  } else if (!strcmp(f[0], "SAY") && n >= 2) {  // SAY 0: chỉ hỏi có được phát không; SAY <số mẫu>: bắt đầu
    const size_t samples = strtoul(f[1], nullptr, 10);
    const bool good = voice::canSpeak() && (!samples || audio::sayBegin(samples, ui::settings.volume));
    if (good && samples && voice::state() == voice::OFF && !ui::reminding()) model.notice.askMs = 0;  // đang nói câu báo
    send(good ? "SAY OK\n" : "SAY NO\n");
  } else if (!strcmp(f[0], "W") && n >= 4) {
    rawFrom = strtoul(f[1], nullptr, 10);
    rawBytes = strtoul(f[2], nullptr, 10) * 2;
    rawCrc = strtoul(f[3], nullptr, 16);
    rawGot = 0;
    rawMs = millis();
  } else if (!strcmp(f[0], "SND") && n >= 3) {  // nghe thử: SND <0..3> <âm lượng>
    audio::play((audio::Sound)constrain(atoi(f[1]), 0, audio::SND_COUNT - 1), constrain(atoi(f[2]), 0, 100));
    send(audio::ready() ? "SND OK\n" : "SND NO_CODEC\n");
  } else if (!strcmp(f[0], "T") && n >= 3) {
    model.epoch = strtoul(f[1], nullptr, 10);
    model.tz = atol(f[2]);
    model.epochMs = millis();
  } else if (!strcmp(f[0], "U") && n >= 10) {
    model.five = {true, atoi(f[1]), (uint32_t)strtoul(f[2], nullptr, 10), atoll(f[6]), atoi(f[7])};
    model.week = {true, atoi(f[3]), (uint32_t)strtoul(f[4], nullptr, 10), atoll(f[8]), atoi(f[9])};
    model.usageAge = strtoul(f[5], nullptr, 10);
    model.usageMs = millis();
  } else if (!strcmp(f[0], "B") && n >= 3) {
    inCount = constrain(atoi(f[1]), 0, MAX_JOBS);
    inTotal = atoi(f[2]);
    inActive = n >= 6 ? atoi(f[3]) : 0;
    inWaiting = n >= 6 ? atoi(f[4]) : 0;
    inAgents = n >= 6 ? atoi(f[5]) : 0;
    memset(incoming, 0, sizeof(incoming));
  } else if (!strcmp(f[0], "S") && n >= 11) {
    const int i = atoi(f[1]);
    if (i < 0 || i >= MAX_JOBS) return;
    Job& j = incoming[i];
    COPY(j.id, f[2]);
    j.state = (JobState)constrain(atoi(f[3]), 0, 2);
    j.elapsed = strtoul(f[4], nullptr, 10);
    j.step = atoi(f[5]);
    j.total = atoi(f[6]);
    COPY(j.name, f[7]);
    COPY(j.project, f[8]);
    COPY(j.activity, f[9]);
    COPY(j.model, f[10]);
    j.agentCount = n >= 12 ? max(0, atoi(f[11])) : 0;
  } else if (!strcmp(f[0], "A") && n >= 5) {
    const int i = atoi(f[1]);
    if (i < 0 || i >= MAX_JOBS || incoming[i].agentShown >= MAX_AGENTS) return;
    Agent& a = incoming[i].agents[incoming[i].agentShown++];
    a.elapsed = strtoul(f[2], nullptr, 10);
    COPY(a.name, f[3]);
    COPY(a.activity, f[4]);
  } else if (!strcmp(f[0], "E")) {
    memcpy(model.jobs, incoming, sizeof(incoming));
    model.jobCount = inCount;
    model.jobTotal = inTotal;
    model.active = inActive;
    model.waiting = inWaiting;
    model.agents = inAgents;
    model.rxMs = stamp();
  } else if (!strcmp(f[0], "P") && n >= 2) {  // P <còn mấy việc hôm nay, -1 = chưa kết nối Nexus> rồi từng cặp <lúc> <tên>
    Plan& p = model.plan;
    p.known = atoi(f[1]) >= 0;
    p.today = max(0, atoi(f[1]));
    p.count = min((n - 2) / 2, MAX_PLAN);
    for (int i = 0; i < p.count; i++) {
      COPY(p.rows[i].at, f[2 + i * 2]);
      COPY(p.rows[i].name, f[3 + i * 2]);
    }
  } else if (!strcmp(f[0], "R") && n >= 5) {  // R <lúc> <im lặng> <tiêu đề> <tên việc> <còn được nhắc lại>
    Reminder& r = model.reminder;
    voice::clear();
    ui::goHome();
    r.at = strtoul(f[1], nullptr, 10);
    r.silent = f[2][0] == '1';
    COPY(r.title, f[3]);
    COPY(r.text, f[4]);
    r.snooze = n < 6 || f[5][0] == '1';
    r.ms = millis();
    r.on = r.fresh = true;
  } else if (!strcmp(f[0], "TAP") && n >= 3) {  // như chạm màn hình, để thử từ máy tính
    ui::tap(atoi(f[1]), atoi(f[2]));
  } else if (!strcmp(f[0], "N") && n >= 4) {
    model.notice.kind = f[1][0];
    COPY(model.notice.title, f[2]);
    COPY(model.notice.text, f[3]);
    model.notice.ms = millis();
    model.notice.spoken = n >= 5 && f[4][0] == '1';
    model.notice.askMs = 0;
    model.notice.fresh = true;
  }
}

// Đổi đường nối thì bỏ phần đang nhận dở
void pickSource() {
  if (Serial.available() > 0) usbMs = stamp();
  const bool want = net::linked() && !(usbMs && millis() - usbMs < USB_HOLD_MS);
  if (want == wireless && (!want || netSession == net::session())) return;
  wireless = want;
  netSession = net::session();
  len = rawBytes = 0;
  overflow = false;
  inCount = inTotal = 0;
}
}  // namespace

void init() {
  Serial.setRxBufferSize(32768);  // đủ một đoạn tiếng 16000 byte cộng một gói tin
  Serial.begin(115200);
  Serial.setTxTimeoutMs(5);  // không treo giao diện khi máy tính không đọc cổng
}

// Driver USB đôi khi giữ tin lại trong bộ đệm tới lần ghi kế tiếp,
// nên sau mỗi tin gửi thêm một dòng trống để đẩy nó đi (cầu nối bỏ qua dòng trống).
void send(const char* text) {
  give((const uint8_t*)text, strlen(text));
  kickMs = stamp();
}

void poll() {
  pickSource();
  if (recAnnounce && !audio::recording()) {
    recAnnounce = false;
    send("RECDONE\n");
  }
  if (kickMs && millis() - kickMs >= KICK_AFTER_MS) {
    kickMs = 0;
    give((const uint8_t*)"\n", 1);
  }
  if (rawBytes) pollRaw();
  while (!rawBytes && ready() > 0) {
    uint8_t c;
    if (!take(&c, 1)) break;
    if (c == '\n') {
      line[len] = 0;
      if (len && !overflow) handle(line);
      len = 0;
      overflow = false;
      if (rawBytes) pollRaw();
    } else if (c != '\r') {
      if (len < sizeof(line) - 1) line[len++] = c;
      else overflow = true;
    }
  }
}

bool online() { return model.rxMs && millis() - model.rxMs < LINK_TIMEOUT_MS; }
bool overWifi() { return wireless && online(); }
void requestRefresh() { send("REFRESH\n"); }
void sendLanguage() { send(ui::settings.english ? "LANG en\n" : "LANG vi\n"); }
}  // namespace link_usb
