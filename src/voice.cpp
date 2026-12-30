#include "voice.h"

#include "audio.h"
#include "model.h"
#include "ui.h"

namespace voice {
bool ok = false;
char heard[200], text[500];

namespace {
constexpr uint32_t THINK_LIMIT_MS = 45000, ANSWER_MS = 10000, AFTER_SPEECH_MS = 4000;
constexpr uint32_t EAR_LIMIT_MS = 3000, EAR_AFTER_SPEECH_MS = 300;
State now = OFF;
uint32_t changedMs = 0, spokeMs = 0, earMs = 0;
void go(State s) {
  now = s;
  changedMs = millis();
}
}  // namespace

State state() { return now; }
uint32_t since() { return millis() - changedMs; }

bool start() {
  audio::sayStop();
  if (!link_usb::online() || !audio::record(audio::MIC_MAX_SECONDS)) return false;
  go(LISTEN);
  link_usb::send("VOICE START\n");
  return true;
}

bool think() {
  if (!link_usb::online() || now == LISTEN || now == THINK) return false;
  audio::sayStop();
  go(THINK);
  return true;
}

void keepEar() { earMs = millis() | 1; }
bool earOpen() { return audio::monitoring(); }

void close() {
  if (now == LISTEN || now == THINK) {
    audio::stopRecord();
    link_usb::send("VOICE CANCEL\n");
  } else if (now == ANSWER) {
    audio::sayStop();
    link_usb::send("HUSH\n");  // máy tính khỏi gửi tiếp phần tiếng còn lại
  }
  go(OFF);
}

void stopMic() {
  if (now != LISTEN) return;
  audio::stopRecord();
  go(THINK);
}

void answer(bool good, const char* h, const char* t) {
  if (now != LISTEN && now != THINK) return;  // đã hủy
  audio::stopRecord();
  ok = good;
  strlcpy(heard, h, sizeof(heard));
  strlcpy(text, t, sizeof(text));
  go(ANSWER);
}

bool canSpeak() {
  return now == ANSWER && audio::ready() && ui::settings.speak && ui::settings.volume && !ui::quietNow();
}

void poll() {
  if (audio::sayActive()) spokeMs = millis();
  // Không nghe lúc đang đọc, để khỏi tự nghe giọng của mình
  audio::monitor(ui::settings.wake && earMs && millis() - earMs < EAR_LIMIT_MS && now != LISTEN && now != THINK &&
                 (!spokeMs || millis() - spokeMs > EAR_AFTER_SPEECH_MS));
  if (now == LISTEN && !audio::recording()) {  // hết 10 giây
    go(THINK);
    link_usb::send("VOICE END\n");
  } else if (now == THINK && since() > THINK_LIMIT_MS) {
    answer(false, "", "Máy tính không trả lời. Cậu thử lại nhé.");
  } else if (now == ANSWER && since() > ANSWER_MS && !audio::saying() && millis() - spokeMs > AFTER_SPEECH_MS) {
    go(OFF);
  }
}
}  // namespace voice
