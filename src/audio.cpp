#include "audio.h"

#include <driver/i2s.h>

#include "display.h"

// Trình tự thanh ghi ES8311 theo driver của Espressif (chế độ slave, MCLK = 256 * 16 kHz)
namespace audio {
namespace {
constexpr int RATE = 16000, ADDR = 0x18, I2C_PORT = 0;
constexpr float PEAK = 0.5f;  // giới hạn biên độ để không quá sức loa nhỏ
constexpr i2s_port_t PORT = I2S_NUM_0;

struct Note {
  uint16_t hz, ms;  // hz 0 = lặng
};
const Note WAITING[] = {{880, 130}, {1175, 220}, {0, 120}, {880, 130}, {1175, 320}};
const Note DONE[] = {{784, 100}, {988, 100}, {1319, 380}};
const Note CLICK[] = {{988, 140}};
const Note LIMIT[] = {{659, 220}, {523, 420}};

struct Request {
  Sound sound;
  uint8_t volume;
};
QueueHandle_t queue = nullptr;
int16_t* clipBuf = nullptr;  // PSRAM
volatile size_t clipLen = 0, clipWant = 0;
volatile bool recBusy = false, recStop = false;
volatile float level = 0;
TaskHandle_t recTask = nullptr;

constexpr size_t RING = MIC_RATE * MIC_MAX_SECONDS;
int16_t* ring = nullptr;  // PSRAM
volatile uint32_t ringTotal = 0, ringFrom = 0;
volatile bool monOn = false, monLive = false;

constexpr Sound SND_SAY = SND_COUNT;
constexpr float SAY_PEAK = 0.8f;
constexpr uint32_t SAY_STALL_MS = 3000;  // máy tính ngừng gửi giữa chừng
int16_t* sayBuf = nullptr;               // PSRAM
volatile size_t sayTotal = 0, sayLen = 0;
volatile bool sayBusy = false, sayQuit = false;
volatile float sayLvl = 0;

bool wr(uint8_t reg, uint8_t val) { return lgfx::i2c::writeRegister8(I2C_PORT, ADDR, reg, val).has_value(); }
int rd(uint8_t reg) {
  auto r = lgfx::i2c::readRegister8(I2C_PORT, ADDR, reg);
  return r.has_value() ? r.value() : -1;
}

bool initCodec() {
  if (rd(0xFD) != 0x83 || rd(0xFE) != 0x11) return false;  // mã chip ES8311
  static const uint8_t seq[][2] = {
      {0x01, 0x30}, {0x02, 0x00}, {0x03, 0x10}, {0x16, 0x24}, {0x04, 0x10}, {0x05, 0x00}, {0x0B, 0x00},
      {0x0C, 0x00}, {0x10, 0x1F}, {0x11, 0x7F}, {0x00, 0x80}, {0x01, 0x3F},                // slave, clock từ MCLK
      {0x07, 0x00}, {0x08, 0xFF}, {0x06, 0x03}, {0x13, 0x10}, {0x1B, 0x0A}, {0x1C, 0x6A},  // chia clock
      {0x09, 0x0C}, {0x0A, 0x0C},                                                          // I2S 16 bit
      {0x17, 0xBF}, {0x44, 0x08}, {0x0E, 0x02}, {0x12, 0x00}, {0x14, 0x1A}, {0x0D, 0x01}, {0x15, 0x40},
      {0x37, 0x48}, {0x45, 0x00}, {0x31, 0x00}, {0x32, 0xBF},  // bật DAC, 0 dB
  };
  for (auto& r : seq)
    if (!wr(r[0], r[1])) return false;
  return true;
}

bool initI2s() {
  i2s_config_t c = {};
  c.mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_TX | I2S_MODE_RX);
  c.sample_rate = RATE;
  c.bits_per_sample = I2S_BITS_PER_SAMPLE_16BIT;
  c.channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT;
  c.communication_format = I2S_COMM_FORMAT_STAND_I2S;
  c.dma_buf_count = 4;
  c.dma_buf_len = 256;
  c.tx_desc_auto_clear = true;
  c.mclk_multiple = I2S_MCLK_MULTIPLE_256;
  if (i2s_driver_install(PORT, &c, 0, nullptr) != ESP_OK) return false;
  i2s_pin_config_t p = {PIN_I2S_MCLK, PIN_I2S_BCLK, PIN_I2S_LRCK, PIN_I2S_DOUT, PIN_I2S_DIN};
  return i2s_set_pin(PORT, &p) == ESP_OK;
}

// Tiếng chuông: sin + hoạ âm bậc 2, tắt dần
void tone(uint16_t hz, uint16_t ms, float amp) {
  int16_t buf[256];  // 128 mẫu stereo
  const int total = RATE * ms / 1000;
  const float step = 2 * PI * hz / RATE;
  for (int i = 0; i < total;) {
    const int n = min(128, total - i);
    for (int k = 0; k < n; k++, i++) {
      float v = 0;
      if (hz) {
        const float env = min(1.f, i / 80.f) * min(1.f, (total - i) / 160.f) * expf(-3.f * i / total);
        v = (0.8f * sinf(step * i) + 0.2f * sinf(2 * step * i)) * env * amp;
      }
      buf[k * 2] = buf[k * 2 + 1] = (int16_t)(v * 32767);
    }
    size_t written;
    i2s_write(PORT, buf, n * 4, &written, portMAX_DELAY);
  }
}

template <size_t N>
void melody(const Note (&notes)[N], float amp) {
  for (const Note& n : notes) tone(n.hz, n.ms, amp);
}

void speak(float amp) {
  int16_t buf[256];  // 128 mẫu stereo
  size_t pos = 0, written;
  uint32_t fedMs = millis();
  while (!sayQuit && pos < sayTotal) {
    const int n = min<size_t>(128, sayLen - pos);
    if (!n) {
      if (millis() - fedMs > SAY_STALL_MS) break;
      sayLvl = 0;
      tone(0, 20, 0);
      continue;
    }
    float sum = 0;
    for (int k = 0; k < n; k++) {
      const float v = sayBuf[pos + k];
      sum += v * v;
      buf[k * 2] = buf[k * 2 + 1] = (int16_t)(v * amp);
    }
    i2s_write(PORT, buf, n * 4, &written, portMAX_DELAY);
    pos += n;
    fedMs = millis();
    sayLvl = max(min(1.f, sqrtf(sum / n) / 9000), sayLvl * 0.9f);
  }
  sayLvl = 0;
}

void task(void*) {
  Request r;
  while (true) {
    xQueueReceive(queue, &r, portMAX_DELAY);
    const float v = min<int>(r.volume, 100) / 100.f, amp = PEAK * v * v;  // tai nghe theo thang log
    digitalWrite(PIN_AUDIO_EN, LOW);  // bật ampli, chờ ổn định để không "bụp"
    tone(0, 60, 0);
    if (r.sound == SND_WAITING) melody(WAITING, amp);
    else if (r.sound == SND_DONE) melody(DONE, amp);
    else if (r.sound == SND_LIMIT) melody(LIMIT, amp);
    else if (r.sound == SND_SAY) speak(SAY_PEAK * v * v);
    else melody(CLICK, amp);
    tone(0, 90, 0);  // đẩy hết bộ đệm DMA (64 ms) rồi mới tắt
    digitalWrite(PIN_AUDIO_EN, HIGH);
    if (r.sound == SND_SAY) sayBusy = false;
  }
}
void setLevel(float sum) {  // tổng bình phương của 256 mẫu
  const float v = min(1.f, sqrtf(sqrtf(sum / 256) / 250));  // giọng nói bình thường khoảng 50..250
  level = max(v, level * 0.8f);
}

void overhear(int16_t* buf, size_t bytes) {
  size_t got;
  for (int i = 0; i < 6; i++) i2s_read(PORT, buf, bytes, &got, portMAX_DELAY);
  ringFrom = ringTotal;
  monLive = true;
  while (monOn && !recBusy) {
    i2s_read(PORT, buf, bytes, &got, portMAX_DELAY);
    uint32_t n = ringTotal;
    float sum = 0;
    for (size_t k = 0; k + 1 < got / 2; k += 2) {
      ring[n++ % RING] = buf[k];
      sum += (float)buf[k] * buf[k];
    }
    ringTotal = n;
    setLevel(sum);
  }
  monLive = false;
  level = 0;
  ringFrom = ringTotal;  // nghe xong là bỏ, không giữ lại tiếng cũ
}

void recorder(void*) {
  static int16_t buf[512];  // 256 mẫu stereo
  size_t got;
  while (true) {
    if (!recBusy && !monOn) ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    if (!recBusy) {
      if (monOn) overhear(buf, sizeof(buf));
      continue;
    }
    for (int i = 0; i < 6; i++) i2s_read(PORT, buf, sizeof(buf), &got, portMAX_DELAY);  // bỏ tiếng cũ còn trong DMA
    size_t n = 0;
    while (n < clipWant && !recStop) {
      i2s_read(PORT, buf, sizeof(buf), &got, portMAX_DELAY);
      float sum = 0;
      for (size_t k = 0; k + 1 < got / 2 && n < clipWant; k += 2) {
        clipBuf[n++] = buf[k];
        sum += (float)buf[k] * buf[k];
      }
      clipLen = n;
      setLevel(sum);
    }
    level = 0;
    recBusy = false;
  }
}
}  // namespace

bool init() {
  pinMode(PIN_AUDIO_EN, OUTPUT);
  digitalWrite(PIN_AUDIO_EN, HIGH);  // ampli bật ở mức thấp
  if (!initI2s() || !initCodec()) return false;
  queue = xQueueCreate(2, sizeof(Request));
  if (queue && xTaskCreatePinnedToCore(task, "audio", 4096, nullptr, 5, nullptr, 0) != pdPASS) queue = nullptr;
  clipBuf = (int16_t*)ps_malloc(MIC_RATE * MIC_MAX_SECONDS * sizeof(int16_t));
  ring = (int16_t*)ps_malloc(RING * sizeof(int16_t));
  if (clipBuf) xTaskCreatePinnedToCore(recorder, "mic", 4096, nullptr, 6, &recTask, 0);
  sayBuf = (int16_t*)ps_malloc(SAY_MAX * sizeof(int16_t));
  return queue;
}

bool record(int seconds) {
  if (!recTask || recBusy) return false;
  clipWant = (size_t)MIC_RATE * constrain(seconds, 1, MIC_MAX_SECONDS);
  clipLen = 0;
  recStop = false;
  recBusy = true;
  xTaskNotifyGive(recTask);
  return true;
}
bool recording() { return recBusy; }

void monitor(bool on) {
  if (on == monOn || !recTask || !ring) return;
  monOn = on;
  if (on) xTaskNotifyGive(recTask);
}
bool monitoring() { return monLive; }
size_t overheard(size_t& from, int16_t* out, size_t max) {
  const uint32_t total = ringTotal, room = RING - MIC_RATE;  // chừa 1 giây đang được ghi đè
  const uint32_t oldest = total - min<uint32_t>(total - ringFrom, room);
  if (from < oldest || from > total) from = oldest;
  const size_t n = min<size_t>(total - from, max);
  for (size_t i = 0; i < n; i++) out[i] = ring[(from + i) % RING];
  return n;
}
const int16_t* clip(size_t& samples) {
  samples = clipLen;
  return clipBuf;
}
void stopRecord() { recStop = true; }
float micLevel() { return level; }

bool ready() { return queue; }

bool sayBegin(size_t samples, uint8_t volume) {
  if (!queue || !sayBuf || sayBusy || !volume || !samples || samples > SAY_MAX) return false;
  sayTotal = samples;
  sayLen = 0;
  sayQuit = false;
  sayBusy = true;
  const Request r = {SND_SAY, volume};
  if (xQueueSend(queue, &r, 0) != pdTRUE) sayBusy = false;
  return sayBusy;
}
int16_t* sayBuffer() { return sayBuf; }
size_t sayReceived() { return sayLen; }
void sayCommit(size_t samples) { sayLen = min<size_t>(samples, (size_t)sayTotal); }
void sayStop() { sayQuit = true; }
bool saying() { return sayBusy && !sayQuit; }
bool sayActive() { return sayBusy; }
float sayLevel() { return sayLvl; }

void play(Sound s, uint8_t volume) {
  if (!queue || !volume || s >= SND_COUNT) return;
  const Request r = {s, volume};
  xQueueSend(queue, &r, 0);  // đang kêu dở và đã có tin chờ thì bỏ qua
}
}  // namespace audio
