#include "fish.h"

#include <Arduino.h>
#include <math.h>

#include "config.h"
#include "particles.h"

namespace fish {

namespace {

struct Fish {
  float x, y, vx, vy;
  float tx, ty;          // đích đang hướng tới
  float retargetIn;      // giây đến lần đổi đích
  float size;            // 0.8 .. 1.3
  float tailPhase, bobPhase;
  float fedPulse;        // 1 -> 0 sau khi ăn
  float bubbleIn;        // giây đến lần thổi bong bóng
  float scaredTimer;     // >0 khi vừa bị chạm giật mình
  int facing;            // +1 sang phải, -1 sang trái
  uint8_t colorIdx;
  bool chasing;
  bool mouthOpen;
  bool backLayer;        // true = lớp xa, false = lớp gần
};

constexpr int count = 5;  // mỗi con một màu
Fish school[count];

int W = 320, H = 240;
bool eatEvent = false;

const char* EAT_WORDS[] = {"chomp", "crunch", "gulp", "nom"};

float frand(float a, float b) { return a + (b - a) * (random(0, 10000) / 10000.0f); }

float marginX() { return 24.0f; }
float minY() { return 30.0f; }
float maxY() { return H - 30.0f; }

void pickTarget(Fish& f) {
  f.tx = frand(marginX(), W - marginX());
  f.ty = frand(minY(), maxY() - 20.0f);
  f.retargetIn = frand(2.0f, 5.5f);
}

void drawOne(LGFX_Sprite& g, const Fish& f, const Theme& th) {
  uint16_t c = th.fish[f.colorIdx % 5];
  if (f.backLayer) c = dim565(c, 165);
  const float s = f.size * (1.0f + 0.18f * f.fedPulse);
  const float d = (float)f.facing;
  const int cx = (int)f.x, cy = (int)f.y;

  const float L = 28.0f * s, Hh = 13.0f * s;
  const int rx = (int)(L * 0.5f), ry = (int)(Hh * 0.5f);
  const uint16_t fill = dim565(c, th.neon ? 38 : (f.backLayer ? 150 : 200));
  const uint16_t glow = dim565(c, 70);
  const float wag = sinf(f.tailPhase) * 4.0f * s;

  // đuôi
  const int t0x = (int)(cx - d * L * 0.42f);
  const int t1x = (int)(cx - d * L * 0.95f);
  const int tyUp = (int)(cy - Hh * 0.55f + wag);
  const int tyDn = (int)(cy + Hh * 0.55f + wag);
  g.fillTriangle(t0x, cy, t1x, tyUp, t1x, tyDn, fill);
  g.drawTriangle(t0x, cy, t1x, tyUp, t1x, tyDn, c);

  // thân
  if (th.neon) g.drawEllipse(cx, cy, rx + 1, ry + 1, glow);
  g.fillEllipse(cx, cy, rx, ry, fill);
  g.drawEllipse(cx, cy, rx, ry, c);

  // vây lưng
  g.drawLine((int)(cx - d * L * 0.05f), cy - ry, (int)(cx - d * L * 0.25f), (int)(cy - ry - Hh * 0.4f), c);
  g.drawLine((int)(cx - d * L * 0.25f), (int)(cy - ry - Hh * 0.4f), (int)(cx - d * L * 0.30f), cy - ry + 1, c);

  // vây bụng nhỏ
  g.drawLine((int)(cx - d * L * 0.04f), cy + ry, (int)(cx - d * L * 0.18f), (int)(cy + ry + Hh * 0.25f), c);

  // miệng há khi chuẩn bị đớp mồi
  if (f.mouthOpen) {
    const int mx = (int)(cx + d * rx);
    g.fillTriangle(mx, cy - 2, mx, cy + 3, (int)(mx - d * 5.0f * s), cy + 1, th.bgBottom);
    g.drawLine(mx, cy - 2, (int)(mx - d * 4.5f * s), cy + 1, c);
    g.drawLine(mx, cy + 3, (int)(mx - d * 4.5f * s), cy + 1, c);
  }

  // mắt
  int er = (int)(s * 1.6f);
  if (er < 1) er = 1;
  const int ex = (int)(cx + d * L * 0.27f);
  const int ey = (int)(cy - ry * 0.25f);
  g.fillCircle(ex, ey, er, 0xFFFF);
  if (er >= 2) g.drawPixel(ex + (d > 0 ? 1 : -1), ey, 0x0000);
}

}  // namespace

void init(int w, int h) {
  W = w;
  H = h;
  eatEvent = false;
  for (int i = 0; i < count; i++) {
    Fish& f = school[i];
    f.x = frand(marginX(), W - marginX());
    f.y = frand(minY(), maxY() - 20.0f);
    f.vx = f.vy = 0;
    f.backLayer = (i % 2 == 1);
    f.size = f.backLayer ? frand(0.75f, 0.95f) : frand(1.0f, 1.3f);
    f.tailPhase = frand(0.f, 6.28f);
    f.bobPhase = frand(0.f, 6.28f);
    f.fedPulse = 0;
    f.bubbleIn = frand(2.f, 6.f);
    f.scaredTimer = 0;
    f.facing = random(0, 2) ? 1 : -1;
    f.colorIdx = i;
    f.chasing = false;
    f.mouthOpen = false;
    pickTarget(f);
  }
}

void scareAt(float x, float y) {
  for (int i = 0; i < count; i++) {
    Fish& f = school[i];
    float dx = f.x - x;
    float dy = f.y - y;
    float dist = sqrtf(dx * dx + dy * dy);
    if (dist < 95.0f) {
      if (dist < 1.0f) {
        dx = (random(0, 2) ? 1.0f : -1.0f);
        dy = -0.5f;
        dist = 1.0f;
      }
      const float push = (1.0f - dist / 95.0f) * 145.0f + 55.0f;
      f.vx = (dx / dist) * push;
      f.vy = (dy / dist) * push;
      f.tx = constrain(f.x + (dx / dist) * 80.0f, marginX(), W - marginX());
      f.ty = constrain(f.y + (dy / dist) * 60.0f, minY(), maxY() - 20.0f);
      f.scaredTimer = 0.65f;
      f.chasing = false;
      f.mouthOpen = false;
      particles::spawnBubble(f.x, f.y, frand(1.2f, 2.4f));
    }
  }
}

bool takeEatEvent() {
  bool e = eatEvent;
  eatEvent = false;
  return e;
}

void update(float dt) {
  for (int i = 0; i < count; i++) {
    Fish& f = school[i];
    f.bobPhase += dt * 2.0f;
    f.fedPulse = f.fedPulse > 0 ? f.fedPulse - dt * 2.0f : 0;
    if (f.scaredTimer > 0) f.scaredTimer -= dt;
    f.mouthOpen = false;

    const int fi = (f.scaredTimer <= 0) ? particles::nearestFood(f.x, f.y) : -1;
    if (fi >= 0) {
      particles::foodPos(fi, &f.tx, &f.ty);
      f.chasing = true;
    } else if (f.scaredTimer <= 0) {
      if (f.chasing) pickTarget(f);
      f.chasing = false;
      f.retargetIn -= dt;
      const float ddx = f.tx - f.x, ddy = f.ty - f.y;
      if (f.retargetIn <= 0 || ddx * ddx + ddy * ddy < 100.0f) pickTarget(f);
    }

    float dx = f.tx - f.x, dy = f.ty - f.y;
    float dist = sqrtf(dx * dx + dy * dy);
    float maxSpeed = (f.scaredTimer > 0 ? 135.0f : (f.chasing ? 95.0f : 38.0f));
    if (f.backLayer) maxSpeed *= 0.82f;
    float dvx = 0, dvy = 0;
    if (dist > 1.0f) {
      float sp = maxSpeed;
      if (!f.chasing && f.scaredTimer <= 0 && dist < 30.0f) sp *= dist / 30.0f;
      dvx = dx / dist * sp;
      dvy = dy / dist * sp;
    }
    const float k = min(1.0f, dt * (f.scaredTimer > 0 ? 5.0f : 3.0f));
    f.vx += (dvx - f.vx) * k;
    f.vy += (dvy - f.vy) * k;

    f.x += f.vx * dt;
    f.y += f.vy * dt + sinf(f.bobPhase) * 5.0f * dt;
    if (f.x < marginX()) f.x = marginX();
    if (f.x > W - marginX()) f.x = W - marginX();
    if (f.y < minY()) f.y = minY();
    if (f.y > maxY()) f.y = maxY();

    if (fabsf(f.vx) > 6.0f) f.facing = f.vx > 0 ? 1 : -1;
    f.tailPhase += dt * (6.0f + sqrtf(f.vx * f.vx + f.vy * f.vy) * 0.14f);

    if (f.chasing && fi >= 0) {
      const float mouthX = f.x + f.facing * 14.0f * f.size;
      float fx, fy;
      particles::foodPos(fi, &fx, &fy);
      const float mx = fx - mouthX, my = fy - f.y;
      const float d2 = mx * mx + my * my;
      if (d2 < (28.0f * f.size) * (28.0f * f.size)) {
        f.mouthOpen = true;
      }
      if (d2 < (10.5f * f.size) * (10.5f * f.size)) {
        particles::eatFood(fi);
        particles::spawnPopup(f.x, f.y - 16.0f, EAT_WORDS[random(0, 4)]);
        particles::spawnBurst(mouthX, f.y - 4.0f, 3);
        f.fedPulse = 1.0f;
        f.mouthOpen = false;
        eatEvent = true;
      }
    }

    f.bubbleIn -= dt;
    if (f.bubbleIn <= 0) {
      particles::spawnBubble(f.x + f.facing * 14.0f * f.size, f.y - 3.0f, frand(1.5f, 3.0f));
      f.bubbleIn = frand(3.0f, 8.0f);
    }
  }
}

void drawBack(LGFX_Sprite& g, const Theme& th) {
  for (int i = 0; i < count; i++) {
    if (school[i].backLayer) drawOne(g, school[i], th);
  }
}

void drawFront(LGFX_Sprite& g, const Theme& th) {
  for (int i = 0; i < count; i++) {
    if (!school[i].backLayer) drawOne(g, school[i], th);
  }
}

}  // namespace fish
