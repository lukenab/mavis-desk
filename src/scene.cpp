#include "scene.h"

#include <Arduino.h>
#include <math.h>

#include "config.h"
#include "particles.h"

namespace scene {

namespace {

constexpr int MAX_DIM = 320;
uint16_t gradient[MAX_DIM];
int W = 320, H = 240;
constexpr int SEAWEED_COUNT = 6;

struct Weed {
  float x, height, phase;
  bool backLayer;
};
Weed weeds[SEAWEED_COUNT];

struct Pebble {
  int x, rx, ry;
  uint8_t shade;
};
constexpr int PEBBLE_COUNT = 7;
Pebble pebbles[PEBBLE_COUNT];

// Cua nhỏ bò dọc đáy cát, tìm ăn thức ăn rơi chạm đáy
struct Crab {
  float x;
  float vx;
  float legPhase;
  float pauseTimer;
  int dir;  // 1 hoặc -1
};
Crab crab;

// Cục sủi oxy cố định dưới góc đáy
constexpr float AIRSTONE_X = 45.0f;
float airstoneTimer = 0.0f;

float sandHeight(int x) { return 14.0f + sinf(x * 0.07f) * 3.0f + sinf(x * 0.19f) * 1.5f; }

void drawSunbeams(LGFX_Sprite& g, const Theme& th, float t) {
  const uint16_t rayColor = th.neon ? rgb565(0, 90, 120) : rgb565(180, 235, 255);
  // 2 chùm tia nắng đung đưa nhẹ từ mặt nước xuống
  for (int b = 0; b < 2; b++) {
    const float topX = (b == 0 ? 77.0f : 211.0f) + sinf(t * 0.45f + b * 2.1f) * 14.0f;
    const float slope = 0.22f + sinf(t * 0.3f + b) * 0.05f;
    const float halfWTop = (b == 0 ? 14.0f : 18.0f);
    const int maxY = H - 55;
    for (int y = 14; y < maxY; y += 2) {
      const float k = (float)(y - 14) / (float)(maxY - 14);
      const float cx = topX + (y - 14) * slope;
      const float hw = halfWTop + k * 20.0f;
      int x0 = (int)(cx - hw);
      int x1 = (int)(cx + hw);
      if (x0 < 0) x0 = 0;
      if (x1 >= W) x1 = W - 1;
      if (x0 >= x1) continue;
      const uint8_t alpha = (uint8_t)((1.0f - k) * (th.neon ? 34.0f : 44.0f));
      const uint16_t c = lerp565(gradient[y], rayColor, alpha);
      g.drawFastHLine(x0, y, x1 - x0 + 1, c);
    }
  }
}

void drawWaterSurface(LGFX_Sprite& g, const Theme& th, float t) {
  const uint16_t surfMain = th.neon ? rgb565(0, 190, 230) : rgb565(190, 240, 255);
  const uint16_t surfDim = th.neon ? rgb565(0, 80, 115) : rgb565(110, 195, 235);
  int prevY = 14;
  for (int x = 0; x < W; x++) {
    const float wave = sinf(x * 0.06f + t * 1.2f) * 2.0f + sinf(x * 0.13f - t * 0.85f) * 1.0f;
    const int wy = 14 + (int)roundf(wave);
    g.drawPixel(x, wy, surfMain);
    g.drawPixel(x, wy + 1, surfDim);
    if (x > 0 && abs(wy - prevY) > 1) {
      g.drawPixel(x, (wy + prevY) / 2, surfMain);
    }
    prevY = wy;
  }
}

void drawWeedList(LGFX_Sprite& g, const Theme& th, float t, bool backLayer) {
  constexpr int SEG = 6;
  for (const auto& w : weeds) {
    if (w.backLayer != backLayer) continue;
    const uint16_t col = backLayer ? th.weedDim : th.weed;
    float px = w.x, py = H - 14.0f;
    for (int i = 1; i <= SEG; i++) {
      const float nx = w.x + sinf(t * 0.75f + w.phase + i * 0.6f) * (i * (backLayer ? 1.6f : 2.3f));
      const float ny = H - 14.0f - i * (w.height / SEG);
      if (th.neon && !backLayer) {
        g.drawLine((int)px - 1, (int)py, (int)nx - 1, (int)ny, th.weedDim);
        g.drawLine((int)px + 2, (int)py, (int)nx + 2, (int)ny, th.weedDim);
      }
      g.drawLine((int)px, (int)py, (int)nx, (int)ny, col);
      if (!backLayer) {
        g.drawLine((int)px + 1, (int)py, (int)nx + 1, (int)ny, col);
      }
      px = nx;
      py = ny;
    }
  }
}

void drawCrab(LGFX_Sprite& g, const Theme& th, float t) {
  const int cx = (int)crab.x;
  const int cy = H - (int)sandHeight(cx) - 3;
  const uint16_t bodyCol = th.neon ? rgb565(255, 70, 120) : rgb565(235, 75, 45);
  const uint16_t outlineCol = th.neon ? rgb565(255, 150, 190) : rgb565(160, 35, 20);

  // Chân bò
  const int step = (int)(sinf(crab.legPhase) * 2.0f);
  for (int i = -1; i <= 1; i += 2) {
    g.drawLine(cx + i * 4, cy + 1, cx + i * 8, cy + 4 + (i * step), outlineCol);
    g.drawLine(cx + i * 3, cy + 2, cx + i * 6, cy + 5 - (i * step), outlineCol);
  }

  // Càng cua nhấp nhô
  const int clawLift = (int)(sinf(t * 3.5f) * 1.5f);
  g.fillCircle(cx - 7, cy - 3 + clawLift, 2, bodyCol);
  g.fillCircle(cx + 7, cy - 3 - clawLift, 2, bodyCol);

  // Thân cua
  g.fillEllipse(cx, cy, 5, 3, bodyCol);
  g.drawEllipse(cx, cy, 5, 3, outlineCol);

  // Mắt
  g.drawPixel(cx - 2, cy - 4, 0xFFFF);
  g.drawPixel(cx + 2, cy - 4, 0xFFFF);
}

}  // namespace

void setTheme(const Theme& th) {
  for (int y = 0; y < H && y < MAX_DIM; y++) {
    gradient[y] = lerp565(th.bgTop, th.bgBottom, (uint8_t)(y * 255 / (H - 1)));
  }
}

void init(int w, int h) {
  W = w;
  H = h;
  for (int i = 0; i < SEAWEED_COUNT; i++) {
    weeds[i].x = (i + 0.5f) * W / SEAWEED_COUNT + random(-8, 9);
    weeds[i].height = 38.0f + random(0, 38);
    weeds[i].phase = random(0, 628) / 100.0f;
    weeds[i].backLayer = (i % 2 == 1);
  }
  const int pxList[PEBBLE_COUNT] = {32, 45, 56, 149, 163, 259, 275};
  const int rxList[PEBBLE_COUNT] = {6, 8, 5, 7, 5, 9, 6};
  const int ryList[PEBBLE_COUNT] = {3, 4, 3, 4, 3, 5, 3};
  for (int i = 0; i < PEBBLE_COUNT; i++) {
    pebbles[i] = {pxList[i], rxList[i], ryList[i], (uint8_t)(120 + (i * 23) % 90)};
  }

  crab = {W * 0.6f, 16.0f, 0.0f, 0.0f, 1};
  airstoneTimer = 0.0f;
  setTheme(THEMES[0]);
}

void update(float dt) {
  // Sủi bọt khí liên tục từ cục sủi oxy góc trái
  airstoneTimer -= dt;
  if (airstoneTimer <= 0.0f) {
    const float sy = H - sandHeight((int)AIRSTONE_X) - 4.0f;
    particles::spawnBubble(AIRSTONE_X + random(-3, 4), sy, 1.4f + (random(0, 18) / 10.0f));
    airstoneTimer = 0.22f + (random(0, 25) / 100.0f);
  }

  // Cua đáy hồ: tìm viên thức ăn đã chạm đáy hoặc đi tuần qua lại
  const int fi = particles::nearestLandedFood(crab.x);
  if (fi >= 0) {
    float fx, fy;
    particles::foodPos(fi, &fx, &fy);
    const float dx = fx - crab.x;
    if (fabsf(dx) < 6.0f) {
      particles::eatFood(fi);
      particles::spawnPopup(crab.x, H - 28.0f, "snip");
      particles::spawnBurst(crab.x, H - 20.0f, 2);
      crab.pauseTimer = 0.4f;
    } else {
      crab.dir = dx > 0 ? 1 : -1;
      crab.x += crab.dir * 26.0f * dt;
      crab.legPhase += dt * 14.0f;
    }
  } else {
    if (crab.pauseTimer > 0) {
      crab.pauseTimer -= dt;
    } else {
      crab.x += crab.dir * 14.0f * dt;
      crab.legPhase += dt * 8.0f;
      if (crab.x < 66.0f) {
        crab.x = 66.0f;
        crab.dir = 1;
        crab.pauseTimer = 0.8f;
      } else if (crab.x > W - 24.0f) {
        crab.x = W - 24.0f;
        crab.dir = -1;
        crab.pauseTimer = 0.8f;
      }
    }
  }
}

void drawBackground(LGFX_Sprite& g, const Theme& th, float t) {
  for (int y = 0; y < H; y++) g.drawFastHLine(0, y, W, gradient[y]);
  drawSunbeams(g, th, t);
  drawWaterSurface(g, th, t);
  // Lớp rong biển phía xa (mờ hơn, nằm sau cá)
  drawWeedList(g, th, t, true);
}

void drawForeground(LGFX_Sprite& g, const Theme& th, float t) {
  // Lớp rong biển phía gần
  drawWeedList(g, th, t, false);

  // Đá cuội & cục sủi oxy ở chân cát
  for (int i = 0; i < PEBBLE_COUNT; i++) {
    const auto& p = pebbles[i];
    const int py = H - (int)sandHeight(p.x) - 1;
    const uint16_t base = th.neon ? rgb565(20, 75, 95) : rgb565(120, 115, 105);
    const uint16_t col = dim565(base, p.shade);
    g.fillEllipse(p.x, py, p.rx, p.ry, col);
    g.drawEllipse(p.x, py, p.rx, p.ry, th.sandLine);
  }

  // Cát đáy hồ
  for (int x = 0; x < W; x++) {
    const int h = (int)sandHeight(x);
    g.drawFastVLine(x, H - h, h, th.sand);
    g.drawPixel(x, H - h, th.sandLine);
  }

  // Chú cua nhỏ dưới đáy
  drawCrab(g, th, t);
}

}  // namespace scene
