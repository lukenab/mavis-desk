#pragma once
#include "display.h"

namespace ui {
struct Settings {
  uint8_t bright;
  uint8_t rotation;  // 1 hoặc 3
  bool led;
  uint8_t volume;  // 0..100, 0 = tắt tiếng
  bool night;      // im lặng từ QUIET_FROM tới QUIET_TO
  bool speak;      // đọc câu trả lời thành tiếng
  bool wake;       // mic luôn mở, chờ gọi "Mavis"
  bool english;    // chữ trên màn hình
  uint8_t loud;    // âm lượng gần nhất khác 0, để bật tiếng lại
  uint8_t look;    // giao diện hồ cá
};
extern Settings settings;

void init(void (*onSettings)());  // onSettings: áp dụng và lưu cài đặt
void setLevels(int volume, int bright);  // phần trăm, -1 = giữ nguyên; áp dụng và lưu
void tap(int x, int y);
void swipe(int dir);  // +1 trang sau, -1 trang trước
void nextPage();
void goHome();  // về trang Chính, đóng thông báo
void showTank(bool on);  // hồ cá phủ cả màn hình; khung nói chuyện, tin báo, lời nhắc vẫn hiện lên trên
bool tankShown();
void draw(LGFX_Sprite& g, float t);
bool quietNow();   // đang trong giờ im lặng
bool reminding();  // đang hiện lời nhắc lịch
bool attention();  // có phiên đang chờ cậu
}  // namespace ui
