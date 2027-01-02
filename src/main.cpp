#include <Arduino.h>
#include <Preferences.h>

#include "audio.h"
#include "config.h"
#include "display.h"
#include "model.h"
#include "net.h"
#include "tank.h"
#include "ui.h"
#include "voice.h"

LGFX lcd;
LGFX_Sprite canvas(&lcd);
static Preferences prefs;

static void applySettings() {
  if (ui::settings.volume) ui::settings.loud = ui::settings.volume;
  lcd.setRotation(ui::settings.rotation);
  lcd.setBrightness(ui::settings.bright);
  prefs.putUChar("bright", ui::settings.bright);
  prefs.putUChar("rot", ui::settings.rotation);
  prefs.putBool("led", ui::settings.led);
  prefs.putUChar("vol", ui::settings.volume);
  prefs.putUChar("loud", ui::settings.loud);
  prefs.putBool("night", ui::settings.night);
  prefs.putBool("speak", ui::settings.speak);
  prefs.putBool("wake", ui::settings.wake);
  prefs.putBool("en", ui::settings.english);
  prefs.putUChar("look", ui::settings.look);
}

static void fatal(const char* msg) {
  lcd.fillScreen(0);
  lcd.setTextColor(0xF800);
  lcd.drawString(msg, 4, 4);
  while (true) delay(1000);
}

// Chạm = nhấc tay gần chỗ đặt xuống; vuốt = kéo ngang trên 50 px
static void pollTouch() {
  static bool down = false;
  static int x0, y0, x1, y1;
  static uint32_t lastMs = 0;
  int32_t x, y;
  if (lcd.getTouch(&x, &y)) {
    if (!down) {
      x0 = x;
      y0 = y;
      down = true;
    }
    x1 = x;
    y1 = y;
    lastMs = millis();
  } else if (down && millis() - lastMs > 60) {
    down = false;
    const int dx = x1 - x0, dy = y1 - y0;
    if (abs(dx) > 50 && abs(dx) > abs(dy) * 2) ui::swipe(dx < 0 ? 1 : -1);
    else if (abs(dx) < 20 && abs(dy) < 20) ui::tap(x0, y0);
  }
}

static void pollButton() {  // nút BOOT: sang trang kế
  static bool stable = true, last = true;
  static uint32_t ms = 0;
  const bool raw = digitalRead(PIN_BOOT_BUTTON);
  if (raw != last) {
    last = raw;
    ms = millis();
  }
  if (raw != stable && millis() - ms > 40) {
    stable = raw;
    if (!stable) ui::nextPage();
  }
}

static void updateLed(float t) {
  static uint32_t ateMs = 0;
  if (tank::ate()) ateMs = stamp();
  uint8_t r = 0, g = 0, b = 0;
  if (audio::recording() || voice::state() == voice::LISTEN) {
    r = 60;  // đang thu mic
  } else if (ui::settings.led && link_usb::online()) {
    if (ui::reminding()) {
      if (fmodf(t, 1.f) < 0.5f) g = 25, b = 35;
    } else if (ui::attention()) {
      if (fmodf(t, 1.f) < 0.5f) r = 40, g = 18;
    } else if (model.notice.kind == 'D' && millis() - model.notice.ms < 5000) {
      g = (uint8_t)(20 + 15 * sinf(t * 6.f));
    } else if (ui::tankShown()) {
      if (ateMs && millis() - ateMs < 400) g = (uint8_t)(40 - (millis() - ateMs) / 10);  // cá vừa ăn
    } else if (model.jobCount && model.jobs[0].state == JOB_BUSY) {
      const float k = 0.5f + 0.5f * sinf(t * 2.f);
      r = (uint8_t)(2 + 10 * k);
      g = (uint8_t)(1 + 3 * k);
    }
  }
  static uint32_t prev = 0xFFFFFFFF;
  const uint32_t now = (uint32_t)r << 16 | g << 8 | b;
  if (now != prev) neopixelWrite(PIN_RGB_LED, r, g, b);
  prev = now;
}

// Dòng SOUND/MUTED để kiểm tra qua USB, cầu nối bỏ qua
static void playSound(audio::Sound s) {
  if (ui::quietNow() || !ui::settings.volume || !audio::ready()) {
    link_usb::send("MUTED\n");
    return;
  }
  audio::play(s, ui::settings.volume);
  char b[16];
  snprintf(b, sizeof(b), "SOUND %d\n", (int)s);
  link_usb::send(b);
}

// Mỗi thông báo mới kêu một lần
static void playNotice() {
  constexpr uint32_t ASK_MS = 4000;  // máy tính không nói được trong chừng này thì "ting"
  Notice& note = model.notice;
  const bool talking = voice::state() != voice::OFF && note.spoken && (note.fresh || note.askMs);
  if (voice::state() == voice::LISTEN || voice::state() == voice::THINK || audio::saying() || talking) {
    note.ms = millis();  // đợi cậu nói xong, hoặc Mavis đọc xong, mới báo
    if (note.askMs) {    // cậu vừa gọi Mavis: nói chuyện xong rồi xin lại
      note.askMs = 0;
      note.fresh = true;
    }
    return;
  }
  if (model.reminder.fresh) {
    model.reminder.fresh = false;
    if (!model.reminder.silent) playSound(audio::SND_WAITING);
  }
  if (ui::reminding()) {
    model.notice.ms = millis();  // lời nhắc đang hiện, tin khác chờ
    return;
  }
  if (note.askMs) {
    if (millis() - note.askMs < ASK_MS) return;
    note.askMs = 0;
  } else {
    if (!note.fresh) return;
    note.fresh = false;
    if (!note.kind) return;  // cậu đã đóng
    if (note.spoken && voice::maySpeak()) {
      note.askMs = stamp();
      link_usb::send("NOTICE\n");
      return;
    }
  }
  const char k = note.kind;
  playSound(k == 'W' ? audio::SND_WAITING : k == 'D' ? audio::SND_DONE : audio::SND_LIMIT);
}

void setup() {
  link_usb::init();
  pinMode(PIN_BOOT_BUTTON, INPUT_PULLUP);

  // Reset chip cảm ứng trước khi khởi tạo I2C
  pinMode(PIN_TOUCH_RST, OUTPUT);
  digitalWrite(PIN_TOUCH_RST, LOW);
  delay(10);
  digitalWrite(PIN_TOUCH_RST, HIGH);
  delay(50);

  lcd.init();
  prefs.begin("mavis", false);
  ui::settings.bright = max<uint8_t>(15, prefs.getUChar("bright", BACKLIGHT_LEVEL));
  ui::settings.rotation = prefs.getUChar("rot", DEFAULT_ROTATION) == 3 ? 3 : 1;
  ui::settings.led = prefs.getBool("led", true);
  ui::settings.volume = min<uint8_t>(100, prefs.getUChar("vol", DEFAULT_VOLUME));
  ui::settings.loud = constrain(prefs.getUChar("loud", ui::settings.volume ? ui::settings.volume : DEFAULT_VOLUME), 1, 100);
  ui::settings.night = prefs.getBool("night", true);
  ui::settings.speak = prefs.getBool("speak", true);
  ui::settings.wake = prefs.getBool("wake", true);
  ui::settings.english = prefs.getBool("en", false);
  ui::settings.look = prefs.getUChar("look", 0) % tank::LOOKS;
  lcd.setRotation(ui::settings.rotation);
  lcd.fillScreen(0);
  lcd.setBrightness(ui::settings.bright);

  canvas.setColorDepth(16);
  canvas.setPsram(true);
  if (!canvas.createSprite(320, 240)) fatal("Khong tao duoc khung hinh");
  audio::init();
  net::init();
  ui::init(applySettings);
}

// Dòng FPS mỗi 5 giây lúc ở hồ cá, để đo độ mượt qua USB; cầu nối bỏ qua
static void tankFrames(uint32_t spent) {
  static uint32_t ms = 0, frames = 0, worst = 0;
  if (!ui::tankShown()) {
    ms = frames = worst = 0;
    return;
  }
  if (!ms) ms = stamp();
  frames++;
  worst = max(worst, spent);
  if (millis() - ms < 5000) return;
  char b[40];
  snprintf(b, sizeof(b), "FPS %.1f %u\n", frames * 1000.f / (millis() - ms), (unsigned)worst);
  link_usb::send(b);
  ms = stamp();
  frames = worst = 0;
}

void loop() {
  const uint32_t start = millis();
  const float t = start / 1000.f;
  link_usb::poll();
  voice::poll();
  playNotice();
  pollTouch();
  pollButton();
  ui::draw(canvas, t);
  canvas.pushSprite(0, 0);
  updateLed(t);
  const uint32_t spent = millis() - start;
  const uint32_t frame = 1000 / (ui::tankShown() ? tank::FPS : TARGET_FPS);
  tankFrames(spent);
  if (spent < frame) delay(frame - spent);
}
