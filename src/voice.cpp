#include "voice.h"

#include "audio.h"
#include "model.h"

namespace voice {
bool ok = false;
char heard[200], text[500];

namespace {
constexpr uint32_t THINK_LIMIT_MS = 45000, ANSWER_MS = 10000;
State now = OFF;
uint32_t changedMs = 0;
void go(State s) {
  now = s;
  changedMs = millis();
}
}  // namespace

State state() { return now; }
uint32_t since() { return millis() - changedMs; }

bool start() {
  if (!link_usb::online() || !audio::record(audio::MIC_MAX_SECONDS)) return false;
  go(LISTEN);
  link_usb::send("VOICE START\n");
  return true;
}

void close() {
  if (now == LISTEN || now == THINK) {
    audio::stopRecord();
    link_usb::send("VOICE CANCEL\n");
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

void poll() {
  if (now == LISTEN && !audio::recording()) {  // hết 10 giây
    go(THINK);
    link_usb::send("VOICE END\n");
  } else if (now == THINK && since() > THINK_LIMIT_MS) {
    answer(false, "", "Máy tính không trả lời. Cậu thử lại nhé.");
  } else if (now == ANSWER && since() > ANSWER_MS) {
    go(OFF);
  }
}
}  // namespace voice
