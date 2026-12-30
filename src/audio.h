#pragma once
#include <Arduino.h>

// Âm báo qua loa rời: codec ES8311 (I2C chung với cảm ứng) + ampli FM8002E
namespace audio {
enum Sound : uint8_t { SND_WAITING, SND_DONE, SND_LIMIT, SND_CLICK, SND_COUNT };

bool init();  // gọi sau lcd.init(); false = không thấy codec
bool ready();
void play(Sound s, uint8_t volume);  // volume 0..100, không chặn giao diện

constexpr int MIC_RATE = 16000, MIC_MAX_SECONDS = 10;
bool record(int seconds);     // thu nền vào PSRAM; false = đang thu hoặc mic chưa sẵn sàng
bool recording();
void stopRecord();
const int16_t* clip(size_t& samples);  // phần đã thu được, đọc được cả khi đang thu
float micLevel();                      // độ lớn hiện tại, 0..1, để vẽ sóng âm

// Mic luôn mở để chờ gọi tên: giữ 10 giây gần nhất, đánh số mẫu liên tục
void monitor(bool on);
bool monitoring();
size_t overheard(size_t& from, int16_t* out, size_t max);  // chép từ mẫu from; from được dời nếu đoạn đó đã mất

// Đọc câu trả lời: máy tính gửi PCM 16 kHz dần vào PSRAM, phát ngay khi có đoạn đầu
constexpr size_t SAY_MAX = 16000 * 20;
bool sayBegin(size_t samples, uint8_t volume);
int16_t* sayBuffer();
size_t sayReceived();
void sayCommit(size_t samples);  // đã nhận đúng tới mẫu này
void sayStop();
bool saying();
bool sayActive();  // gồm cả lúc đang tắt loa
float sayLevel();  // độ lớn đang phát, 0..1
}  // namespace audio
