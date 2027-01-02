#pragma once
#include "display.h"

// Các màn hình chọn mạng, gõ mật khẩu và ghép với máy tính; phủ cả màn hình
namespace wifi_ui {
void open();  // chưa lưu mạng thì dò mạng, có rồi thì xem mạng đang dùng
void close();
bool shown();
void draw(LGFX_Sprite& g);
void tap(int x, int y);
void swipe(int dir);
void waves(LGFX_Sprite& g, int cx, int y, uint16_t c);  // biểu tượng Wi-Fi, y là chấm dưới cùng
}  // namespace wifi_ui
