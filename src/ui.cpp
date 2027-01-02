#include "ui.h"

#include "audio.h"
#include "fonts.h"
#include "kit.h"
#include "model.h"
#include "net.h"
#include "tank.h"
#include "voice.h"
#include "wifi_ui.h"

namespace ui {
Settings settings = {BACKLIGHT_LEVEL, DEFAULT_ROTATION, true, DEFAULT_VOLUME, true, true, true, false, DEFAULT_VOLUME, 0};

Font f12, f15, f26;

namespace {

void loadFont(Font& f, const uint8_t* p, size_t n, int adv) {
  f.data.set(p, n);
  f.vlw.loadFont(&f.data);
  f.adv = adv;
}

enum Page { HOME, JOBS, SETUP, PAGE_COUNT };
int page = HOME;
bool inTank = false;
char detailId[12] = "";  // đang xem chi tiết phiên nào
uint32_t refreshMs = 0;
void (*notifySettings)() = nullptr;

}  // namespace

// ---- chữ: font đơn cách nên bề rộng = số ký tự * adv ----
int glyphs(const char* s) {
  int n = 0;
  for (; *s; s++) n += (*s & 0xC0) != 0x80;
  return n;
}
static const char* skip(const char* s, int n) {
  while (*s && n > 0) {
    s++;
    while ((*s & 0xC0) == 0x80) s++;
    n--;
  }
  return s;
}
void put(LGFX_Sprite& g, Font& f, int x, int y, uint16_t color, const char* s, int maxW) {
  const int fit = maxW / f.adv;
  g.setFont(&f.vlw);
  g.setTextDatum(lgfx::top_left);  // hồ cá căn giữa chữ nổi trên cùng canvas
  g.setTextColor(color);
  if (glyphs(s) <= fit) {
    g.drawString(s, x, y);
  } else {
    String cut(s);
    cut.remove(skip(s, fit - 1) - s);
    cut += "…";
    g.drawString(cut, x, y);
  }
}
void putRight(LGFX_Sprite& g, Font& f, int right, int y, uint16_t c, const char* s) {
  put(g, f, right - glyphs(s) * f.adv, y, c, s);
}
void putCenter(LGFX_Sprite& g, Font& f, int cx, int y, uint16_t c, const char* s) {
  put(g, f, cx - glyphs(s) * f.adv / 2, y, c, s);
}

namespace {
// Xuống dòng theo từ, dòng cuối bị dài thì thêm "…"
void wrap(LGFX_Sprite& g, Font& f, int x, int y, int maxW, int lines, int lh, uint16_t c, const char* s) {
  const int fit = maxW / f.adv;
  for (int i = 0; i < lines && *s; i++, y += lh) {
    if (i == lines - 1 || glyphs(s) <= fit) {
      put(g, f, x, y, c, s, maxW);
      return;
    }
    const char* hard = skip(s, fit);
    const char* cut = hard;
    while (cut > s && *cut != ' ') cut--;
    if (cut == s) cut = hard;
    String part(s);
    part.remove(cut - s);
    put(g, f, x, y, c, part.c_str(), maxW);
    s = cut;
    while (*s == ' ') s++;
  }
}

String span(uint32_t sec) {
  const uint32_t m = sec / 60, h = m / 60, d = h / 24;
  char b[24];
  if (d) snprintf(b, sizeof(b), tr("%un%ug", "%ud%uh"), (unsigned)d, (unsigned)(h % 24));
  else if (h) snprintf(b, sizeof(b), tr("%ug%02u", "%uh%02u"), (unsigned)h, (unsigned)(m % 60));
  else snprintf(b, sizeof(b), tr("%up", "%um"), (unsigned)m);
  return b;
}
uint32_t elapsed(uint32_t atRx) { return atRx + (millis() - model.rxMs) / 1000; }

const char* stateName(JobState s) {
  return s == JOB_WAITING ? tr("Cần cậu xem", "Needs you") : s == JOB_BUSY ? tr("Đang làm việc", "Working") : tr("Đang rảnh", "Idle");
}
uint16_t stateColor(JobState s) { return s == JOB_WAITING ? AMBER : s == JOB_BUSY ? CORAL : GREEN; }
uint16_t usageColor(int p) { return p >= 95 ? RED : p >= 80 ? AMBER : CORAL; }
uint16_t ghostColor(int p) { return p >= 95 ? rgb(0x7F3A3A) : p >= 80 ? rgb(0x7D6432) : rgb(0x7A4A38); }

// "14:17" nếu trong hôm nay, "T5 12g" nếu là ngày khác
String etaText(int64_t eta) {
  const int64_t local = eta + model.tz, today = ((int64_t)nowEpoch() + model.tz) / 86400;
  const int sec = local % 86400;
  char b[12];
  if (local / 86400 == today) {
    snprintf(b, sizeof(b), "%02d:%02d", sec / 3600, sec / 60 % 60);
  } else {
    const int wd = (local / 86400 + 4) % 7;  // 0 = Chủ nhật
    static const char* days[] = {"Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"};
    if (settings.english) snprintf(b, sizeof(b), "%s %dh", days[wd], sec / 3600);
    else if (wd) snprintf(b, sizeof(b), "T%d %dg", wd + 1, sec / 3600);
    else snprintf(b, sizeof(b), "CN %dg", sec / 3600);
  }
  return b;
}

const Job* findDetail() {
  for (int i = 0; i < model.jobCount; i++)
    if (!strcmp(model.jobs[i].id, detailId)) return &model.jobs[i];
  return nullptr;
}

// ---- thành phần ----
void micIcon(LGFX_Sprite& g, int x, int y, uint16_t c) {
  g.fillRoundRect(x + 3, y, 5, 9, 2, c);
  g.drawArc(x + 5, y + 7, 5, 5, 0, 180, c);
  g.drawFastVLine(x + 5, y + 12, 3, c);
  g.drawFastHLine(x + 2, y + 15, 7, c);
}

void header(LGFX_Sprite& g, const char* title) {
  g.fillCircle(13, 16, 4, link_usb::online() ? GREEN : RED);
  const bool wifi = link_usb::overWifi();
  if (wifi) wifi_ui::waves(g, 34, 20, GREEN);
  put(g, f15, wifi ? 50 : 24, 7, TEXT, title, wifi ? 195 : 220);
  char b[8] = "--:--";
  if (const uint32_t e = nowEpoch()) {
    const uint32_t s = (uint32_t)((int64_t)e + model.tz) % 86400;
    snprintf(b, sizeof(b), "%02u:%02u", (unsigned)(s / 3600), (unsigned)(s / 60 % 60));
  }
  putRight(g, f15, 311, 7, TEXT, b);
  // Mic: đỏ đang nghe câu hỏi, xanh chờ gọi tên, xám tạm không nghe
  if (audio::recording() || voice::state() == voice::LISTEN) micIcon(g, 249, 8, RED);
  else if (voice::earOpen()) micIcon(g, 249, 8, TEAL);
  else if (settings.wake && voice::state() != voice::OFF) micIcon(g, 249, 8, DIM);
}

void nav(LGFX_Sprite& g) {
  const char* names[PAGE_COUNT] = {tr("Chính", "Home"), tr("Công việc", "Jobs"), tr("Cài đặt", "Settings")};
  g.drawFastHLine(0, NAV_Y, W, LINE);
  for (int i = 0; i < PAGE_COUNT; i++) {
    const int cx = W * (2 * i + 1) / 6;
    if (i == page) g.fillRect(cx - 32, NAV_Y, 64, 3, CORAL);
    putCenter(g, f12, cx, NAV_Y + 9, i == page ? TEXT : DIM, names[i]);
  }
}

void progress(LGFX_Sprite& g, int x, int y, int w, const Job& j) {
  if (j.total <= 0) return;
  char b[24];
  snprintf(b, sizeof(b), "%d/%d", j.step, j.total);
  const int bw = w - glyphs(b) * f12.adv - 8;
  g.fillRoundRect(x, y + 5, bw, 5, 2, LINE);
  const int fill = bw * constrain(j.step, 0, j.total) / j.total;
  if (fill > 4) g.fillRoundRect(x, y + 5, fill, 5, 2, stateColor(j.state));
  putRight(g, f12, x + w, y, DIM, b);
}

// Linh vật: nét mặt đổi theo trạng thái
// mood: JobState, 3 = mất kết nối; mouth: độ mở miệng khi đang đọc 0..1, -1 = không đọc;
// awake: đang trò chuyện nên mở mắt dù không có việc
void mascot(LGFX_Sprite& g, int cx, int cy, int mood, float t, float mouth = -1, bool awake = false) {
  const uint16_t body = mood == 3 ? DIM : mood == JOB_WAITING ? AMBER : CORAL;
  const int bob = mood == 3 ? 0 : (int)roundf(sinf(t * (mood == JOB_IDLE ? 1.5f : 4.f)) * 2.f);
  cy += bob;
  g.fillRoundRect(cx - 22, cy + 24, 9, 11, 3, body);
  g.fillRoundRect(cx + 13, cy + 24, 9, 11, 3, body);
  const int arm = mood == JOB_BUSY ? (int)(sinf(t * 10.f) * 4.f) : mood == JOB_WAITING ? -12 : 0;
  g.fillRoundRect(cx - 40, cy + 1 + arm, 12, 9, 4, body);
  g.fillRoundRect(cx + 28, cy + 1 - (mood == JOB_BUSY ? arm : -arm), 12, 9, 4, body);
  g.fillRoundRect(cx - 32, cy - 27, 64, 54, 14, body);
  const bool blink = fmodf(t, 3.7f) < 0.13f;
  const int look = mood == JOB_BUSY ? (int)(sinf(t * 1.7f) * 5.f) : 0;
  for (int s = -1; s <= 1; s += 2) {
    const int ex = cx + s * 14 + look, ey = cy - 5;
    if (mood == 3) {
      g.drawWideLine(ex - 4, ey - 4, ex + 4, ey + 4, 1.5f, DARK);
      g.drawWideLine(ex - 4, ey + 4, ex + 4, ey - 4, 1.5f, DARK);
    } else if ((mood == JOB_IDLE && !awake) || blink) {
      g.fillRoundRect(ex - 5, ey, 11, 3, 1, DARK);
    } else {
      g.fillRoundRect(ex - 4, ey - 7, 8, mood == JOB_WAITING ? 16 : 13, 4, DARK);
    }
  }
  if (mouth >= 0) g.fillEllipse(cx, cy + 14, 7, 1 + (int)(5 * mouth), DARK);
  else if (mood == JOB_WAITING) g.fillCircle(cx, cy + 14, 4, DARK);
  else if (mood != 3) g.fillRoundRect(cx - 6, cy + 11, 12, 3, 1, DARK);
}

// Trợ lý phụ: bản nhỏ của linh vật, nhún lệch nhịp nhau
void miniMascots(LGFX_Sprite& g, int cx, int y, int count, float t) {
  const int n = min(count, MAX_AGENTS);
  int x = cx - (n * 22 - 6) / 2;
  for (int i = 0; i < n; i++, x += 22) {
    const int by = y + (int)roundf(sinf(t * 6.f + i * 2.f) * 1.5f);
    g.fillRoundRect(x + 3, by + 10, 3, 5, 1, TEAL);
    g.fillRoundRect(x + 10, by + 10, 3, 5, 1, TEAL);
    g.fillRoundRect(x, by, 16, 12, 4, TEAL);
    g.fillRect(x + 4, by + 3, 2, 4, DARK);
    g.fillRect(x + 10, by + 3, 2, 4, DARK);
  }
}

void usageCard(LGFX_Sprite& g, int x, const char* label, const Usage& u, uint32_t window) {
  constexpr int Y = 126, CW = 148, H = 76, BW = CW - 20;
  g.fillRoundRect(x, Y, CW, H, 8, CARD);
  put(g, f12, x + 10, Y + 7, DIM, label);
  if (!u.valid || u.pct < 0) {
    put(g, f26, x + 10, Y + 22, DIM, "--");
    g.fillRoundRect(x + 10, Y + 59, BW, 8, 4, LINE);
    return;
  }
  const uint32_t now = nowEpoch();
  char b[8];
  snprintf(b, sizeof(b), "%d%%", u.pct);
  put(g, f26, x + 10, Y + 22, TEXT, b);
  g.fillRoundRect(x + 10, Y + 59, BW, 8, 4, LINE);
  const bool current = u.reset && now && u.reset > now;
  if (current && u.eta >= 0) {  // phần mờ: nhịp này tới lúc làm mới thì dùng tới đâu
    const int ghost = BW * constrain(u.projected, 0, 100) / 100;
    if (ghost > 4) g.fillRoundRect(x + 10, Y + 59, ghost, 8, 4, ghostColor(u.pct));
  }
  const int fill = BW * constrain(u.pct, 0, 100) / 100;
  if (fill > 0) g.fillRoundRect(x + 10, Y + 59, max(fill, 4), 8, min(4, max(fill, 4) / 2), usageColor(u.pct));
  if (!u.reset || !now) return;
  if (u.reset <= now) {
    putRight(g, f12, x + CW - 10, Y + 7, GREEN, tr("vừa làm mới", "just reset"));
    return;
  }
  const char* word = tr("đủ dùng", "enough");
  uint16_t color = GREEN;
  String eta;
  if (u.pct >= 100) {
    word = tr("đã hết", "used up");
    color = RED;
  } else if (u.eta < 0) {
    word = tr("đang đo…", "measuring…");
    color = DIM;
  } else if (u.eta > 0) {
    eta = String(tr("hết ", "out ")) + etaText(u.eta);
    word = eta.c_str();
    color = AMBER;
  }
  putRight(g, f12, x + CW - 10, Y + 32, color, word);
  const uint32_t left = u.reset - now;
  putRight(g, f12, x + CW - 10, Y + 7, DIM, (settings.english ? span(left) + " left" : "còn " + span(left)).c_str());
  if (left < window) {  // vạch: thời gian của chu kỳ đã trôi tới đâu
    const int mx = x + 10 + (int)((uint64_t)BW * (window - left) / window);
    g.fillRect(mx - 1, Y + 55, 2, 16, TEXT);
  }
}

// Chấm đỏ đang thu và sóng tiếng nói của cậu, tallest là chiều cao cột lớn nhất
void micBars(LGFX_Sprite& g, int dotX, int dotY, int x, int cy, int tallest) {
  static float bars[26];
  static uint32_t lastMs = 0;
  const uint32_t ms = voice::since();
  if (millis() - lastMs > 45) {
    if (ms < 100) memset(bars, 0, sizeof(bars));
    lastMs = millis();
    memmove(bars, bars + 1, sizeof(bars) - sizeof(bars[0]));
    bars[25] = audio::micLevel();
  }
  if (ms % 1000 < 600) g.fillCircle(dotX, dotY, 4, RED);
  for (int i = 0; i < 26; i++) {
    const int h = 4 + (int)((tallest - 4) * bars[i]);
    g.fillRoundRect(x + i * 8, cy - h / 2, 4, h, 2, TEAL);
  }
}

void thinkDots(LGFX_Sprite& g, int x, int y) {
  for (int i = 0; i < 3; i++) g.fillCircle(x + i * 16, y, 4, (int)(voice::since() / 300 % 3) == i ? TEAL : LINE);
}

// Chỗ bên phải linh vật trong lúc nói chuyện
void drawVoice(LGFX_Sprite& g, int x, int w) {
  const uint32_t ms = voice::since();
  if (voice::state() == voice::LISTEN) {
    micBars(g, x + 4, 45, x, 76, 34);
    put(g, f15, x + 15, 36, TEXT, tr("Đang nghe cậu", "Listening"));
    put(g, f12, x, 104, DIM, tr("Nói xong tự dừng. Chạm: hủy", "Stops when you do. Tap: end"), w);
  } else if (voice::state() == voice::THINK) {
    put(g, f15, x, 42, TEAL, tr("Đang hiểu câu nói", "Thinking"), w);
    thinkDots(g, x + 4, 78);
    if (ms > 2000) put(g, f12, x, 98, DIM, tr("Lần đầu chờ thêm vài giây", "The first time takes longer"), w);
  } else {
    g.fillRoundRect(x - 6, 32, w + 12, 90, 8, CARD);
    g.fillTriangle(x - 6, 68, x - 6, 82, x - 13, 75, CARD);
    char b[210];
    snprintf(b, sizeof(b), "“%s”", voice::heard);
    if (voice::heard[0]) put(g, f12, x + 2, 37, DIM, b, w - 6);
    g.drawFastHLine(x + 2, 54, w - 6, LINE);
    wrap(g, f12, x + 2, 58, w - 6, 4, 15, voice::ok ? TEXT : AMBER, voice::text);
  }
}

// Sóng âm dưới linh vật lúc đang đọc
void speechBars(LGFX_Sprite& g, int cx, int cy) {
  static float bars[9];
  static uint32_t lastMs = 0;
  if (millis() - lastMs > 45) {
    lastMs = millis();
    memmove(bars, bars + 1, sizeof(bars) - sizeof(bars[0]));
    bars[8] = audio::sayLevel();
  }
  for (int i = 0; i < 9; i++) {
    const int h = 3 + (int)(14 * bars[i]);
    g.fillRoundRect(cx - 26 + i * 6, cy - h / 2, 3, h, 1, TEAL);
  }
}

// Nói chuyện trong lúc đang ở hồ cá: khung ở đáy, cá vẫn bơi phía trên
void drawTankVoice(LGFX_Sprite& g) {
  const voice::State s = voice::state();
  if (s == voice::LISTEN || s == voice::THINK) {
    g.fillRoundRect(44, 176, 232, 54, 10, CARD);
    g.drawRoundRect(44, 176, 232, 54, 10, TEAL);
    if (s == voice::LISTEN) {
      put(g, f15, 74, 181, TEXT, tr("Đang nghe cậu", "Listening"));
      micBars(g, 62, 190, 57, 213, 22);
    } else {
      putCenter(g, f15, W / 2, 181, TEAL, tr("Đang hiểu câu nói", "Thinking"));
      thinkDots(g, W / 2 - 16, 213);
    }
  } else if (s == voice::ANSWER) {
    const int lines = constrain(glyphs(voice::text) / 36 + 1, 1, 4), h = 37 + lines * 15, y = 232 - h;
    const bool speaking = audio::saying();
    g.fillRoundRect(8, y, 304, h, 10, CARD);
    char b[210];
    snprintf(b, sizeof(b), "“%s”", voice::heard);
    if (voice::heard[0]) put(g, f12, 20, y + 6, DIM, b, speaking ? 214 : 280);
    if (speaking) speechBars(g, 274, y + 12);
    g.drawFastHLine(20, y + 24, 280, LINE);
    wrap(g, f12, 20, y + 28, 280, lines, 15, voice::ok ? TEXT : AMBER, voice::text);
  }
}

// Từ 2 phiên đang chạy: mỗi phiên một dòng tên và một dòng việc đang làm
void activeJobs(LGFX_Sprite& g, int x, int w) {
  char b[48];
  if (model.waiting) snprintf(b, sizeof(b), tr("%d phiên cần cậu", "%d need you"), model.waiting);
  else snprintf(b, sizeof(b), tr("%d phiên đang làm", "%d sessions active"), model.active);
  put(g, f15, x, 33, stateColor(model.waiting ? JOB_WAITING : JOB_BUSY), b, w);
  for (int i = 0; i < 2; i++) {
    const Job& j = model.jobs[i];
    const int y = 54 + i * 33;
    int room = w - 9;
    g.fillRoundRect(x, y + 3, 3, 26, 1, stateColor(j.state));
    if (j.total > 0) {
      snprintf(b, sizeof(b), "%d/%d", j.step, j.total);
      putRight(g, f12, x + w, y, DIM, b);
      room -= (glyphs(b) + 1) * f12.adv;
    }
    put(g, f12, x + 9, y, TEXT, j.name, room);
    put(g, f12, x + 9, y + 15, j.state == JOB_WAITING ? AMBER : DIM, j.activity, w - 9);
  }
}

// Lúc rảnh: ba việc sắp tới trên Nexus
void upcoming(LGFX_Sprite& g, int x, int w) {
  put(g, f15, x, 33, TEAL, tr("Sắp tới", "Coming up"), 120);
  if (model.plan.today) {
    char b[24];
    snprintf(b, sizeof(b), tr("hôm nay %d", "%d today"), model.plan.today);
    putRight(g, f12, x + w, 36, DIM, b);
  }
  for (int i = 0; i < model.plan.count; i++) {
    const int y = 55 + i * 20;
    put(g, f12, x, y, i ? DIM : TEAL, model.plan.rows[i].at);
    put(g, f12, x + 44, y, TEXT, model.plan.rows[i].name, w - 44);
  }
}

// Chưa nối với máy tính: mời nối Wi-Fi
constexpr int WIFI_Y = 146, WIFI_H = 36;
void drawOffline(LGFX_Sprite& g) {
  g.fillRoundRect(8, 40, 304, 156, 10, CARD);
  wifi_ui::waves(g, 160, 78, net::up() ? TEAL : DIM);
  putCenter(g, f15, 160, 92, TEXT, tr("Chưa nối với máy tính", "Not connected to the PC"));
  putCenter(g, f12, 160, 116, DIM, net::up()       ? tr("Đang tìm máy tính qua Wi-Fi", "Looking for it over Wi-Fi")
                                   : net::saved() ? tr("Đang vào mạng Wi-Fi đã lưu", "Joining your saved Wi-Fi")
                                                  : tr("Cắm dây USB, hoặc nối qua Wi-Fi", "Plug in USB, or connect over Wi-Fi"));
  g.fillRoundRect(70, WIFI_Y, 180, WIFI_H, 7, CORAL);
  putCenter(g, f15, 160, WIFI_Y + 8, DARK, net::saved() ? tr("Xem Wi-Fi", "Wi-Fi details") : tr("Nối Wi-Fi", "Connect Wi-Fi"));
}

void drawHome(LGFX_Sprite& g, float t) {
  header(g, tr("Trợ lý Claude", "Claude Assistant"));
  const bool on = link_usb::online();
  if (!on && voice::state() == voice::OFF) return drawOffline(g);
  const Job* j = model.jobCount ? &model.jobs[0] : nullptr;
  const bool talking = voice::state() != voice::OFF, listening = voice::state() == voice::LISTEN;
  const int agents = on && !talking ? model.agents : 0;
  const bool hint = on && !talking && !agents;
  if (agents) miniMascots(g, 54, 107, agents, t);
  if (listening) {
    g.drawRoundRect(8, 30, 92, 92, 14, TEAL);
    g.drawRoundRect(9, 31, 90, 90, 13, TEAL);
  }
  if (hint && voice::earOpen()) putCenter(g, f12, 54, 107, TEAL, tr("Gọi “Mavis”", "Say “Mavis”"));
  else if (hint) putCenter(g, f12, 54, 107, DIM, tr("Chạm để nói", "Tap to talk"));
  const bool speaking = talking && audio::saying();
  if (speaking) speechBars(g, 54, 111);
  mascot(g, 54, speaking ? 62 : agents || hint ? 67 : listening ? 74 : 76, !on ? 3 : j ? j->state : JOB_IDLE, t,
         speaking ? audio::sayLevel() : -1, talking);
  constexpr int X = 106, TW = 206;
  if (talking) {
    drawVoice(g, X, TW);
  } else if (!on) {
    put(g, f15, X, 42, RED, tr("Mất kết nối", "Disconnected"), TW);
    wrap(g, f12, X, 66, TW, 3, 16, DIM, tr("Cậu cắm cáp USB và chạy cầu nối trên máy tính nhé.", "Plug in the USB cable and start the bridge on your PC."));
  } else if (!model.active && model.plan.count) {
    upcoming(g, X, TW);
  } else if (!j) {
    put(g, f15, X, 42, GREEN, tr("Đang rảnh", "Idle"), TW);
    wrap(g, f12, X, 66, TW, 3, 16, DIM, tr("Chưa có phiên Claude nào đang mở.", "No Claude session is open."));
  } else if (model.active > 1 && model.jobCount > 1) {
    activeJobs(g, X, TW);
  } else {
    put(g, f15, X, 36, stateColor(j->state), stateName(j->state), TW);
    put(g, f12, X, 57, TEXT, j->name, TW);
    if (agents) {
      char b[48];
      snprintf(b, sizeof(b), tr("+%d trợ lý phụ đang chạy", "+%d subagents running"), agents);
      put(g, f12, X, 74, DIM, j->activity, TW);
      put(g, f12, X, 89, TEAL, b, TW);
    } else {
      wrap(g, f12, X, 74, TW, 2, 15, DIM, j->activity);
    }
    progress(g, X, 106, TW, *j);
  }
  usageCard(g, 8, tr("5 giờ", "5 hours"), model.five, 5 * 3600);
  usageCard(g, 164, tr("Tuần", "Week"), model.week, 7 * 86400);
}

constexpr int ROW_Y = 34, ROW_H = 43;

void drawJobs(LGFX_Sprite& g) {
  if (detailId[0]) {
    const Job* j = findDetail();
    if (j) {
      header(g, tr("< Quay lại", "< Back"));
      put(g, f15, 12, 36, stateColor(j->state), stateName(j->state));
      putRight(g, f12, 308, 38, DIM, span(elapsed(j->elapsed)).c_str());
      if (j->agentShown) {
        put(g, f12, 12, 58, TEXT, j->name, 296);
        put(g, f12, 12, 74, DIM, j->activity, 296);
        g.fillRoundRect(8, 93, 304, 91, 8, CARD);
        for (int i = 0; i < j->agentShown; i++) {
          const Agent& a = j->agents[i];
          const int y = 96 + i * 29;
          const String tm = span(elapsed(a.elapsed));
          g.fillRoundRect(16, y + 4, 3, 21, 1, TEAL);
          put(g, f12, 26, y, TEXT, a.name, 270 - (int)tm.length() * f12.adv);
          putRight(g, f12, 304, y, DIM, tm.c_str());
          put(g, f12, 26, y + 14, DIM, a.activity, 278);
        }
        progress(g, 12, 187, 296, *j);
        return;
      }
      wrap(g, f12, 12, 60, 296, 2, 16, TEXT, j->name);
      put(g, f12, 12, 96, DIM, (String(j->project) + (j->model[0] ? " · " : "") + j->model).c_str(), 296);
      g.fillRoundRect(8, 116, 304, 62, 8, CARD);
      wrap(g, f12, 18, 123, 284, 3, 17, TEXT, j->activity);
      progress(g, 12, 187, 296, *j);
      return;
    }
    detailId[0] = 0;  // phiên đã đóng
  }
  char title[40];
  snprintf(title, sizeof(title), tr("Công việc (%d)", "Jobs (%d)"), model.jobTotal);
  header(g, title);
  if (!model.jobCount) {
    putCenter(g, f12, W / 2, 110, DIM, tr("Chưa có phiên Claude nào đang mở.", "No Claude session is open."));
    return;
  }
  for (int i = 0; i < model.jobCount; i++) {
    const Job& j = model.jobs[i];
    const int y = ROW_Y + i * ROW_H;
    g.fillRoundRect(8, y, 304, ROW_H - 4, 7, CARD);
    g.fillRoundRect(8, y, 5, ROW_H - 4, 2, stateColor(j.state));
    const String tm = span(elapsed(j.elapsed));
    put(g, f12, 22, y + 4, TEXT, j.name, 278 - (int)tm.length() * f12.adv);
    putRight(g, f12, 304, y + 4, DIM, tm.c_str());
    int room = 282;
    if (j.agentCount) {
      char b[16];
      snprintf(b, sizeof(b), tr("+%d phụ", "+%d sub"), j.agentCount);
      putRight(g, f12, 304, y + 20, TEAL, b);
      room -= (glyphs(b) + 1) * f12.adv;
    }
    put(g, f12, 22, y + 20, j.state == JOB_WAITING ? AMBER : DIM, j.activity, room);
  }
}

// Trang Cài đặt: lưới 2 cột x 3 hàng, mỗi ô là một mục
constexpr int TILE_Y = 36, TILE_H = 57;

int tile(LGFX_Sprite& g, int i, const char* label) {  // trả về x của ô
  const int x = 8 + i % 2 * 156, y = TILE_Y + i / 2 * TILE_H;
  g.fillRoundRect(x, y, 148, 52, 8, CARD);
  put(g, f12, x + 10, y + 5, DIM, label, 132);
  return x;
}
void stepTile(LGFX_Sprite& g, int i, const char* label, const char* value, uint16_t color = TEXT) {
  const int x = tile(g, i, label), y = TILE_Y + i / 2 * TILE_H + 22;
  g.fillRoundRect(x + 8, y, 40, 25, 6, LINE);
  g.fillRoundRect(x + 100, y, 40, 25, 6, LINE);
  putCenter(g, f15, x + 28, y + 3, TEXT, "-");
  putCenter(g, f15, x + 120, y + 3, TEXT, "+");
  putCenter(g, f12, x + 74, y + 5, color, value);
}
// Ô có hai công tắc
void pairTile(LGFX_Sprite& g, int i, const char* a, bool aOn, const char* b, bool bOn) {
  const int x = tile(g, i, a), y = TILE_Y + i / 2 * TILE_H + 22;
  putRight(g, f12, x + 138, y - 17, DIM, b);
  for (int k = 0; k < 2; k++) {
    const bool on = k ? bOn : aOn;
    g.fillRoundRect(x + 8 + k * 69, y, 63, 25, 6, on ? CORAL : LINE);
    putCenter(g, f12, x + 39 + k * 69, y + 5, on ? DARK : TEXT, on ? tr("Bật", "On") : tr("Tắt", "Off"));
  }
}

// Ô có hai nút bấm
void twoButtons(LGFX_Sprite& g, int i, const char* a, const char* textA, const char* b, const char* textB, bool onB = false) {
  const int x = tile(g, i, a), y = TILE_Y + i / 2 * TILE_H + 22;
  putRight(g, f12, x + 138, y - 17, DIM, b);
  for (int k = 0; k < 2; k++) {
    g.fillRoundRect(x + 8 + k * 69, y, 63, 25, 6, k && onB ? CORAL : LINE);
    putCenter(g, f12, x + 39 + k * 69, y + 5, k && onB ? DARK : TEXT, k ? textB : textA);
  }
}

void drawSetup(LGFX_Sprite& g) {
  header(g, tr("Cài đặt", "Settings"));
  char b[48];
  snprintf(b, sizeof(b), "%d%%", settings.bright * 100 / 255);
  stepTile(g, 0, tr("Độ sáng", "Brightness"), b);
  snprintf(b, sizeof(b), "%d%%", settings.volume);
  if (!audio::ready()) stepTile(g, 1, tr("Âm lượng", "Volume"), tr("Lỗi", "Error"), RED);
  else stepTile(g, 1, tr("Âm lượng", "Volume"), settings.volume ? b : tr("Tắt", "Off"), settings.volume ? TEXT : RED);
  pairTile(g, 2, tr("Đèn báo", "LED"), settings.led, tr("Giọng đọc", "Speech"), settings.speak);
  pairTile(g, 3, tr("Im ban đêm", "Quiet night"), settings.night, tr("Gọi tên", "Wake"), settings.wake);
  twoButtons(g, 4, tr("Màn hình", "Screen"), tr("Lật", "Flip"), tr("Ngôn ngữ", "Language"), tr("Việt", "English"));
  twoButtons(g, 5, tr("Hạn mức", "Usage"), refreshMs && millis() - refreshMs < 4000 ? tr("Đang đọc", "Reading") : tr("Cập nhật", "Refresh"),
             "Wi-Fi", net::up() ? tr("Đã nối", "Joined") : net::saved() ? tr("Đang nối", "Joining") : tr("Nối", "Connect"), net::up());
}

void tapSetup(int x, int y) {
  if (y < TILE_Y || y >= TILE_Y + 3 * TILE_H) return;
  const int i = (y - TILE_Y) / TILE_H * 2 + (x >= W / 2);
  const int dir = x % (W / 2) < W / 4 ? -1 : 1;  // nửa trái ô là bớt, nửa phải là thêm
  switch (i) {
    case 0: settings.bright = constrain((int)settings.bright + dir * 25, 15, 255); break;
    case 1:
      settings.volume = constrain((int)settings.volume + dir * 20, 0, 100);
      audio::play(audio::SND_CLICK, settings.volume);
      break;
    case 2:
      if (dir < 0) settings.led = !settings.led;
      else settings.speak = !settings.speak;
      break;
    case 3:
      if (dir < 0) settings.night = !settings.night;
      else settings.wake = !settings.wake;
      break;
    case 4:
      if (dir < 0) {
        settings.rotation = settings.rotation == 1 ? 3 : 1;
      } else {
        settings.english = !settings.english;
        link_usb::sendLanguage();
      }
      break;
    default:
      if (dir > 0) return wifi_ui::open();
      refreshMs = stamp();
      link_usb::requestRefresh();
      return;
  }
  notifySettings();
}

bool noticeVisible() {
  if (reminding()) return false;
  const Notice& n = model.notice;
  if (!n.kind) return false;
  if (voice::state() == voice::LISTEN || voice::state() == voice::THINK) return false;
  if (voice::state() == voice::ANSWER && (audio::saying() || (n.spoken && n.fresh))) return false;  // đừng che câu trả lời
  const uint32_t age = millis() - n.ms;
  if (n.kind == 'W') return age < 1500 || attention();  // giữ tới khi cậu xử lý hoặc chạm
  return age < 10000;
}

constexpr int BTN_Y = 132, BTN_H = 34, SNOOZE_X = 26, SNOOZE_W = 164, CLOSE_X = 198, CLOSE_W = 98;

void drawReminder(LGFX_Sprite& g) {
  const Reminder& r = model.reminder;
  g.fillRoundRect(12, 40, 296, 138, 10, BG);
  g.fillRoundRect(14, 42, 292, 134, 9, CARD);
  g.drawRoundRect(13, 41, 294, 136, 10, TEAL);
  g.drawRoundRect(14, 42, 292, 134, 9, TEAL);
  char b[48];
  const uint32_t now = nowEpoch();
  if (!r.at || !now) {
    strlcpy(b, r.title, sizeof(b));
  } else if (r.at > now) {
    const unsigned m = (r.at - now + 59) / 60;
    if (m < 60) snprintf(b, sizeof(b), tr("Còn %u phút", "In %u min"), m);
    else snprintf(b, sizeof(b), tr("Còn %s", "In %s"), span(m * 60).c_str());
  } else if (now - r.at < 60) {
    strcpy(b, tr("Tới giờ rồi", "It is time"));
  } else {
    snprintf(b, sizeof(b), tr("Đã qua %u phút", "%u min ago"), (unsigned)((now - r.at) / 60));
  }
  put(g, f15, 26, 51, TEAL, b, 220);
  if (r.at) {
    const uint32_t s = (uint32_t)((int64_t)r.at + model.tz) % 86400;
    snprintf(b, sizeof(b), "%02u:%02u", (unsigned)(s / 3600), (unsigned)(s / 60 % 60));
    putRight(g, f12, 296, 53, DIM, b);
  }
  wrap(g, f15, 26, 76, 268, 2, 19, TEXT, r.text);
  if (!r.snooze) {
    g.fillRoundRect(SNOOZE_X, BTN_Y, CLOSE_X + CLOSE_W - SNOOZE_X, BTN_H, 7, LINE);
    putCenter(g, f12, (SNOOZE_X + CLOSE_X + CLOSE_W) / 2, BTN_Y + 10, TEXT, tr("Đóng", "Close"));
    return;
  }
  g.fillRoundRect(SNOOZE_X, BTN_Y, SNOOZE_W, BTN_H, 7, LINE);
  g.fillRoundRect(CLOSE_X, BTN_Y, CLOSE_W, BTN_H, 7, LINE);
  putCenter(g, f12, SNOOZE_X + SNOOZE_W / 2, BTN_Y + 10, TEXT, tr("Nhắc lại sau 10 phút", "Again in 10 min"));
  putCenter(g, f12, CLOSE_X + CLOSE_W / 2, BTN_Y + 10, TEXT, tr("Đóng", "Close"));
}

void closeReminder(bool snooze) {
  model.reminder.on = model.reminder.fresh = false;
  if (audio::saying()) {
    audio::sayStop();
    link_usb::send("HUSH\n");
  }
  if (snooze) link_usb::send("SNOOZE\n");
}

void closeNotice() {
  model.notice.kind = 0;
  model.notice.askMs = 0;
  if (voice::state() == voice::OFF && audio::saying()) {  // đang nói câu báo xong việc
    audio::sayStop();
    link_usb::send("HUSH\n");
  }
}

void drawNotice(LGFX_Sprite& g) {
  const Notice& n = model.notice;
  const uint16_t c = n.kind == 'D' ? GREEN : AMBER;
  g.fillRoundRect(12, 48, 296, 122, 10, BG);
  g.fillRoundRect(14, 50, 292, 118, 9, CARD);
  g.drawRoundRect(13, 49, 294, 120, 10, c);
  g.drawRoundRect(14, 50, 292, 118, 9, c);
  put(g, f15, 26, 60, c, n.title, 270);
  wrap(g, f12, 26, 86, 268, 3, 17, TEXT, n.text);
  putRight(g, f12, 296, 146, DIM, tr("Chạm để đóng", "Tap to close"));
}

}  // namespace

bool quietNow() {
  const uint32_t e = nowEpoch();
  if (!settings.night || !e) return false;
  const int h = (uint32_t)((int64_t)e + model.tz) % 86400 / 3600;
  return h >= QUIET_FROM || h < QUIET_TO;
}

bool reminding() {
  constexpr uint32_t REMIND_MS = 600000;  // không ai chạm thì tự đóng, bằng thời gian "nhắc lại sau"
  return model.reminder.on && millis() - model.reminder.ms < REMIND_MS && voice::state() == voice::OFF && link_usb::online();
}

bool attention() {
  if (!link_usb::online()) return false;
  for (int i = 0; i < model.jobCount; i++)
    if (model.jobs[i].state == JOB_WAITING) return true;
  return false;
}

void init(void (*onSettings)()) {
  notifySettings = onSettings;
  loadFont(f12, F12_VLW, sizeof(F12_VLW), F12_ADV);
  loadFont(f15, F15_VLW, sizeof(F15_VLW), F15_ADV);
  loadFont(f26, F26_VLW, sizeof(F26_VLW), F26_ADV);
}

void setLevels(int volume, int bright) {
  if (volume >= 0) settings.volume = min(volume, 100);
  if (bright >= 0) settings.bright = constrain((bright * 255 + 99) / 100, 15, 255);  // làm tròn lên để trang Cài đặt hiện đúng số
  if (volume >= 0 || bright >= 0) notifySettings();
}

void swipe(int dir) {
  if (reminding()) return closeReminder(false);
  if (noticeVisible()) {
    closeNotice();
    return;
  }
  if (wifi_ui::shown()) return wifi_ui::swipe(dir);
  if (inTank) {
    settings.look = (settings.look + 1) % tank::LOOKS;
    return notifySettings();
  }
  detailId[0] = 0;
  page = constrain(page + dir, 0, PAGE_COUNT - 1);
}

void goHome() {
  if (!model.notice.spoken || !(model.notice.fresh || model.notice.askMs)) closeNotice();  // tin chưa kịp nói thì để dành
  detailId[0] = 0;
  page = HOME;
}

void showTank(bool on) {
  if (on) wifi_ui::close();
  inTank = on;
  page = HOME;
  detailId[0] = 0;
}
bool tankShown() { return inTank; }

void nextPage() {
  if (reminding()) return closeReminder(false);
  closeNotice();
  if (wifi_ui::shown()) return wifi_ui::close();
  if (inTank) return showTank(false);
  detailId[0] = 0;
  page = (page + 1) % PAGE_COUNT;
}

void tap(int x, int y) {
  if (reminding()) {  // chạm trượt ra ngoài hai nút thì bỏ qua, khỏi mất lời nhắc
    if (y >= BTN_Y - 6 && y < BTN_Y + BTN_H + 8) closeReminder(model.reminder.snooze && x < (SNOOZE_X + SNOOZE_W + CLOSE_X) / 2);
    return;
  }
  if (noticeVisible()) {
    closeNotice();
    return;
  }
  if (wifi_ui::shown()) return wifi_ui::tap(x, y);
  if (inTank) {
    if (voice::state() != voice::OFF) voice::close();
    else tank::tap(x, y);
    return;
  }
  if (y >= NAV_Y - 4) {
    page = constrain(x * PAGE_COUNT / W, 0, PAGE_COUNT - 1);
    detailId[0] = 0;
    return;
  }
  if (page == HOME) {
    if (!link_usb::online() && voice::state() == voice::OFF) {
      if (y >= WIFI_Y - 6 && y < WIFI_Y + WIFI_H + 6 && x >= 60 && x < 260) wifi_ui::open();
    } else if (y > 32 && y < 122) {
      if (voice::state() != voice::OFF) {
        voice::close();
      } else if (x < 100) {  // chạm linh vật: nói chuyện
        voice::start();
      } else if (model.jobCount) {
        strlcpy(detailId, model.jobs[0].id, sizeof(detailId));
        page = JOBS;
      }
    }
  } else if (page == JOBS) {
    if (detailId[0]) {
      if (y < 34) detailId[0] = 0;
    } else if (y >= ROW_Y) {
      const int i = (y - ROW_Y) / ROW_H;
      if (i < model.jobCount) strlcpy(detailId, model.jobs[i].id, sizeof(detailId));
    }
  } else {
    tapSetup(x, y);
  }
}

void draw(LGFX_Sprite& g, float t) {
  if (wifi_ui::shown()) {
    g.fillScreen(BG);
    if (voice::state() != voice::OFF) voice::close();
    wifi_ui::draw(g);
  } else if (inTank) {
    tank::draw(g, settings.look);
    if (!link_usb::online()) {
      g.fillCircle(13, 30, 4, RED);
      put(g, f12, 24, 23, TEXT, tr("Mất kết nối", "Disconnected"));
    }
    drawTankVoice(g);
  } else {
    g.fillScreen(BG);
    if (page != HOME && voice::state() != voice::OFF) voice::close();  // rời trang giữa lúc nói
    if (page == HOME) drawHome(g, t);
    else if (page == JOBS) drawJobs(g);
    else drawSetup(g);
    nav(g);
  }
  if (reminding()) drawReminder(g);
  else if (noticeVisible()) drawNotice(g);
}
}  // namespace ui
