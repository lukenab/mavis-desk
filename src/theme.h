#pragma once
#include <stdint.h>

constexpr uint16_t rgb565(uint8_t r, uint8_t g, uint8_t b) {
  return (uint16_t)(((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3));
}

// Nội suy giữa hai màu RGB565, t = 0..255
inline uint16_t lerp565(uint16_t a, uint16_t b, uint8_t t) {
  int ar = (a >> 11) & 31, ag = (a >> 5) & 63, ab = a & 31;
  int br = (b >> 11) & 31, bg = (b >> 5) & 63, bb = b & 31;
  int r = ar + ((br - ar) * t) / 255;
  int g = ag + ((bg - ag) * t) / 255;
  int bl = ab + ((bb - ab) * t) / 255;
  return (uint16_t)((r << 11) | (g << 5) | bl);
}

// k = 0 là đen, k = 255 giữ nguyên màu
inline uint16_t dim565(uint16_t c, uint8_t k) { return lerp565(0, c, k); }

struct Theme {
  const char* name;
  bool neon;
  uint16_t bgTop, bgBottom;
  uint16_t sand, sandLine;
  uint16_t weed, weedDim;
  uint16_t bubble, food, text;
  uint16_t fish[5];
};

constexpr int THEME_COUNT = 2;
extern const Theme THEMES[THEME_COUNT];
