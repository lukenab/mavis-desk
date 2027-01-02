#pragma once
#include "ui.h"

// Màu, chữ và hàm vẽ dùng chung cho các màn hình (ui.cpp, wifi_ui.cpp)
namespace ui {
constexpr uint16_t rgb(uint32_t c) {
  return (uint16_t)(((c >> 8) & 0xF800) | ((c >> 5) & 0x07E0) | ((c >> 3) & 0x001F));
}
constexpr uint16_t BG = rgb(0x12151A), CARD = rgb(0x1F242C), LINE = rgb(0x39414D), TEXT = rgb(0xF2EFE8),
                   DIM = rgb(0x9AA3AF), CORAL = rgb(0xE07B56), GREEN = rgb(0x6CC49A), AMBER = rgb(0xF2B84B),
                   RED = rgb(0xF0635A), TEAL = rgb(0x5DB7C9), DARK = rgb(0x23130D);
constexpr int W = 320, NAV_Y = 210;

struct Font {
  lgfx::PointerWrapper data;
  lgfx::VLWfont vlw;
  int adv;
};
extern Font f12, f15, f26;

inline const char* tr(const char* vi, const char* en) { return settings.english ? en : vi; }
int glyphs(const char* s);
void put(LGFX_Sprite& g, Font& f, int x, int y, uint16_t color, const char* s, int maxW = W);
void putRight(LGFX_Sprite& g, Font& f, int right, int y, uint16_t c, const char* s);
void putCenter(LGFX_Sprite& g, Font& f, int cx, int y, uint16_t c, const char* s);
}  // namespace ui
