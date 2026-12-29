#pragma once
#include <Arduino.h>

// Âm báo qua loa rời: codec ES8311 (I2C chung với cảm ứng) + ampli FM8002E
namespace audio {
enum Sound : uint8_t { SND_WAITING, SND_DONE, SND_LIMIT, SND_CLICK, SND_COUNT };

bool init();  // gọi sau lcd.init(); false = không thấy codec
bool ready();
void play(Sound s, uint8_t volume);  // volume 0..100, không chặn giao diện
}  // namespace audio
