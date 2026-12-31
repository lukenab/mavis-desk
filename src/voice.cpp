#include "voice.h"

#include "audio.h"
#include "model.h"
#include "ui.h"

namespace voice {
bool ok = false;
char heard[200], text[500];

namespace {
constexpr uint32_t THINK_LIMIT_MS = 45000, ANSWER_MS = 10000, AFTER_SPEECH_MS = 6500;  // còn hiện trong lúc chờ cậu hỏi tiếp
constexpr uint32_t FOLLOW_LIMIT_MS = 15000;
constexpr uint32_t EAR_LIMIT_MS = 3000, EAR_AFTER_SPEECH_MS = 100;
State now = OFF;
uint32_t changedMs = 0, spokeMs = 0, earMs = 0, answerMs = 0;
bool passive = false;  // đang nghe câu hỏi tiếp bằng mic luôn mở, không phải bản thu riêng
void go(State s) {
  now = s;
  passive = false;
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
  if (!link_usb::online() || (!passive && (now == LISTEN || now == THINK))) return false;
  audio::sayStop();
  go(THINK);
  return true;
}

void follow(int step) {
  if (step == 1 && now == ANSWER && !audio::sayActive()) {
    answerMs = changedMs;
    go(LISTEN);
    passive = true;
  } else if (step == 2 && now == LISTEN && passive) {
    go(THINK);
    passive = true;
  } else if (!step && passive) {
    go(ANSWER);  // hiện lại câu trả lời cũ, hết giờ thì tự đóng
    changedMs = answerMs;
  }
}

void keepEar() { earMs = stamp(); }
bool earOpen() { return audio::monitoring(); }

void close() {
  if (passive) {
    link_usb::send("HUSH\n");
  } else if (now == LISTEN || now == THINK) {
    audio::stopRecord();
    link_usb::send("VOICE CANCEL\n");
  } else if (now == ANSWER) {
    audio::sayStop();
    link_usb::send("HUSH\n");  // máy tính khỏi gửi tiếp phần tiếng còn lại
  }
  go(OFF);
}

void clear() {
  if (now != ANSWER) return;
  audio::sayStop();
  go(OFF);
}

void stopMic() {
  if (now != LISTEN || passive) return;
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

bool maySpeak() { return audio::ready() && ui::settings.speak && ui::settings.volume && !ui::quietNow(); }

bool canSpeak() {
  return (now == ANSWER || ui::reminding() || (now == OFF && model.notice.askMs)) && maySpeak();
}

void poll() {
  if (audio::sayActive()) spokeMs = millis();
  // Không nghe lúc đang đọc, để khỏi tự nghe giọng của mình
  audio::monitor(ui::settings.wake && earMs && millis() - earMs < EAR_LIMIT_MS && (now != LISTEN || passive) && now != THINK &&
                 (!spokeMs || millis() - spokeMs > EAR_AFTER_SPEECH_MS));
  if (passive && since() > FOLLOW_LIMIT_MS) {
    follow(0);
  } else if (now == LISTEN && !passive && !audio::recording()) {  // hết 10 giây
    go(THINK);
    link_usb::send("VOICE END\n");
  } else if (now == THINK && since() > THINK_LIMIT_MS) {
    answer(false, "", "The computer is not answering, sir.");
  } else if (now == ANSWER && since() > ANSWER_MS && !audio::saying() && millis() - spokeMs > AFTER_SPEECH_MS) {
    go(OFF);
  }
}
}  // namespace voice
