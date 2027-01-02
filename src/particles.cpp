#include "particles.h"

#include <Arduino.h>
#include <math.h>
#include <string.h>

#include "config.h"

namespace particles {

namespace {

struct Bubble {
  bool alive;
  float x, y, r, vy, phase;
};

struct Food {
  bool alive;
  bool landed;
  float x, y, vy, phase, life;
};

struct Popup {
  bool alive;
  float x, y, life;
  const char* text;
};

struct Ripple {
  bool alive;
  float x, y, r, maxR, life;
};

constexpr int MAX_BUBBLES = 36, MAX_FOOD = 28;
constexpr int MAX_POPUPS = 6;
constexpr int MAX_RIPPLES = 5;

Bubble bubbles[MAX_BUBBLES];
Food foods[MAX_FOOD];
Popup popups[MAX_POPUPS];
Ripple ripples[MAX_RIPPLES];

int W = 320, H = 240;
float ambientTimer = 0;

float frand(float a, float b) { return a + (b - a) * (random(0, 10000) / 10000.0f); }

}  // namespace

void init(int w, int h) {
  W = w;
  H = h;
  memset(bubbles, 0, sizeof(bubbles));
  memset(foods, 0, sizeof(foods));
  memset(popups, 0, sizeof(popups));
  memset(ripples, 0, sizeof(ripples));
  ambientTimer = 0;
}

void spawnBubble(float x, float y, float r) {
  for (auto& b : bubbles) {
    if (!b.alive) {
      b = {true, x, y, r, frand(18.f, 34.f), frand(0.f, 6.28f)};
      return;
    }
  }
}

void spawnBurst(float x, float y, int n) {
  for (int i = 0; i < n; i++) {
    spawnBubble(x + frand(-4.f, 4.f), y + frand(-3.f, 3.f), frand(1.5f, 3.2f));
  }
}

void spawnRipple(float x, float y) {
  for (auto& rp : ripples) {
    if (!rp.alive) {
      const bool onSurface = (y < 24.0f);
      rp = {true, x, onSurface ? 15.0f : y, 2.0f, onSurface ? 22.0f : 34.0f, 1.0f};
      return;
    }
  }
}

void dropFood(float x, int n) {
  spawnRipple(x, 15.0f);
  for (int i = 0; i < n; i++) {
    for (auto& f : foods) {
      if (!f.alive) {
        f = {true, false, x + frand(-22.f, 22.f), frand(-10.f, 12.f),
             frand(26.f, 42.f), frand(0.f, 6.28f), 9.0f};
        break;
      }
    }
  }
}

int nearestFood(float x, float y) {
  int best = -1;
  float bestD = 1e12f;
  for (int i = 0; i < MAX_FOOD; i++) {
    if (!foods[i].alive || foods[i].y < 14) continue;  // chưa vào mặt nước thì bỏ qua
    float dx = foods[i].x - x, dy = foods[i].y - y;
    float d = dx * dx + dy * dy;
    if (d < bestD) {
      bestD = d;
      best = i;
    }
  }
  return best;
}

int nearestLandedFood(float x) {
  int best = -1;
  float bestD = 1e12f;
  for (int i = 0; i < MAX_FOOD; i++) {
    if (!foods[i].alive || !foods[i].landed) continue;
    float d = fabsf(foods[i].x - x);
    if (d < bestD) {
      bestD = d;
      best = i;
    }
  }
  return best;
}

void foodPos(int i, float* x, float* y) {
  *x = foods[i].x;
  *y = foods[i].y;
}

void eatFood(int i) { foods[i].alive = false; }

void spawnPopup(float x, float y, const char* text) {
  for (auto& p : popups) {
    if (!p.alive) {
      p = {true, x, y, 0.9f, text};
      return;
    }
  }
}

void update(float dt) {
  // Bong bóng tự nhiên rải rác từ đáy hồ
  ambientTimer -= dt;
  if (ambientTimer <= 0) {
    spawnBubble(frand(18.f, W - 18.f), H - 26.f, frand(1.5f, 3.8f));
    ambientTimer = frand(0.9f, 2.5f);
  }

  for (auto& b : bubbles) {
    if (!b.alive) continue;
    b.y -= b.vy * dt;
    b.phase += dt * 3.0f;
    b.x += sinf(b.phase) * 12.0f * dt;
    if (b.y < 15) {
      b.alive = false;  // vỡ ở mặt nước
    }
  }

  const float sandY = H - 22.0f;
  for (auto& f : foods) {
    if (!f.alive) continue;
    if (!f.landed) {
      f.y += f.vy * dt;
      f.phase += dt * 4.0f;
      f.x += sinf(f.phase) * 8.0f * dt;
      if (f.y >= sandY - frand(0.f, 5.f)) f.landed = true;
    } else {
      f.life -= dt;
      if (f.life <= 0) f.alive = false;
    }
  }

  for (auto& rp : ripples) {
    if (!rp.alive) continue;
    rp.life -= dt * 1.4f;
    rp.r += (rp.maxR - rp.r) * dt * 4.2f;
    if (rp.life <= 0) rp.alive = false;
  }

  for (auto& p : popups) {
    if (!p.alive) continue;
    p.y -= 18.0f * dt;
    p.life -= dt;
    if (p.life <= 0) p.alive = false;
  }
}

void draw(LGFX_Sprite& g, const Theme& th) {
  // Vòng sóng nước
  for (const auto& rp : ripples) {
    if (!rp.alive) continue;
    uint16_t c = dim565(th.bubble, (uint8_t)(rp.life * 200));
    int rx = (int)rp.r;
    int ry = rp.y <= 18.0f ? max(1, rx / 3) : rx;
    g.drawEllipse((int)rp.x, (int)rp.y, rx, ry, c);
    if (rx > 6) {
      g.drawEllipse((int)rp.x, (int)rp.y, rx * 2 / 3, max(1, ry * 2 / 3), dim565(c, 130));
    }
  }

  // Bong bóng
  for (const auto& b : bubbles) {
    if (!b.alive) continue;
    int r = (int)(b.r + 0.5f);
    if (th.neon) g.drawCircle((int)b.x, (int)b.y, r + 1, dim565(th.bubble, 60));
    g.drawCircle((int)b.x, (int)b.y, r, th.bubble);
    if (r >= 3) g.drawPixel((int)b.x - 1, (int)b.y - 1, 0xFFFF);
  }

  // Hạt thức ăn
  for (const auto& f : foods) {
    if (!f.alive) continue;
    uint16_t c = th.food;
    if (f.landed && f.life < 2.0f) c = dim565(c, (uint8_t)(f.life * 127));  // mờ dần
    g.fillCircle((int)f.x, (int)f.y, 2, c);
  }

  // Chữ nổi (chomp / snip)
  g.setFont(&lgfx::fonts::Font2);
  g.setTextDatum(lgfx::middle_center);
  for (const auto& p : popups) {
    if (!p.alive) continue;
    uint16_t c = dim565(th.text, (uint8_t)(min(1.0f, p.life * 2.0f) * 255));
    g.setTextColor(c);
    g.drawString(p.text, (int)p.x, (int)p.y);
  }
}

}  // namespace particles
