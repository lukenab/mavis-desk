#include "fish.h"

#include <Arduino.h>
#include <math.h>

#include "particles.h"

// Cá bơi chậm rãi: giữ hướng lâu, quay đầu bằng cách xoay thân từ từ chứ không lật ngay, để nhìn lâu không chóng mặt
namespace fish {
namespace {

constexpr int count = 5;  // mỗi con một màu
constexpr float MARGIN_X = 24, MIN_Y = 30, WALL = 46;  // tới gần thành hồ chừng này thì quay lại
constexpr float TURN_S = 0.8f;                         // giây để quay đầu xong
constexpr float CRUISE_MIN = 24, CRUISE_MAX = 36, CHASE = 75, FLEE = 110;  // điểm ảnh mỗi giây
constexpr float FEAR_S = 1.6f;                         // giật mình dịu dần trong chừng này giây
constexpr float REACH = 14;                            // từ giữa thân tới miệng

struct Fish {
  float x, y;
  float v, vy;           // tốc độ dọc theo thân (âm là lùi nhẹ) và tốc độ lên xuống
  float cruise, glide;   // nhịp bơi riêng của từng con, lúc nhanh lúc chậm
  float want, yaw;       // hướng muốn quay tới và hướng hiện tại, -1 trái .. 1 phải
  float k;               // sin của yaw: bề rộng và chiều của thân khi nhìn ngang
  float tilt;            // độ dốc của thân khi bơi lên xuống
  float ty, decideIn;    // độ sâu muốn tới, giây đến lần đổi ý
  float fear;            // 1 -> 0 sau khi bị chạm giật mình
  float size, tailPhase, bobPhase, fedPulse, bubbleIn;
  uint8_t colorIdx;
  bool chasing, mouthOpen, backLayer;
};

Fish school[count];
int W = 320, H = 240;
bool eatEvent = false;

const char* EAT_WORDS[] = {"chomp", "crunch", "gulp", "nom"};

float frand(float a, float b) { return a + (b - a) * (random(0, 10000) / 10000.0f); }
float clampf(float v, float a, float b) { return v < a ? a : v > b ? b : v; }
float deep(float y) { return clampf(y, MIN_Y + 4, H - 54.0f); }

// Thường bơi tiếp về phía trước, chỉ đổi độ sâu; lâu lâu mới quay lại giữa chừng
void decide(Fish& f) {
  f.decideIn = frand(6, 12);
  f.ty = deep(f.y + frand(-55, 55));
  if (random(0, 5) == 0 && f.x > 90 && f.x < W - 90) f.want = -f.want;
}

// Thân hình bầu dục nghiêng, vẽ theo từng cột. filled = false thì chỉ vẽ viền
void drawBody(LGFX_Sprite& g, int cx, int cy, int rx, int ry, float slope, uint16_t edge, uint16_t fill, bool filled) {
  int lastTop = 0, lastBottom = 0;
  for (int i = -rx; i <= rx; i++) {
    const float u = i / (rx + 0.3f);
    const int half = (int)lroundf(ry * sqrtf(max(0.0f, 1 - u * u))), mid = cy + (int)lroundf(i * slope);
    const int top = mid - half, bottom = mid + half, x = cx + i;
    if (i == -rx || i == rx) {
      g.drawFastVLine(x, top, bottom - top + 1, edge);
    } else {
      if (filled) g.drawFastVLine(x, top, bottom - top + 1, fill);
      g.drawPixel(x, top, edge);
      g.drawPixel(x, bottom, edge);
    }
    if (i > -rx) {  // nối viền với cột trước cho khỏi hở
      if (top < lastTop) g.drawFastVLine(x, top, lastTop - top, edge);
      else if (top > lastTop) g.drawFastVLine(x - 1, lastTop, top - lastTop, edge);
      if (bottom > lastBottom) g.drawFastVLine(x, lastBottom + 1, bottom - lastBottom, edge);
      else if (bottom < lastBottom) g.drawFastVLine(x - 1, bottom + 1, lastBottom - bottom, edge);
    }
    lastTop = top;
    lastBottom = bottom;
  }
}

void drawOne(LGFX_Sprite& g, const Fish& f, const Theme& th) {
  uint16_t c = th.fish[f.colorIdx % 5];
  if (f.backLayer) c = dim565(c, 165);
  const float s = f.size * (1.0f + 0.18f * f.fedPulse);
  const float d = f.k >= 0 ? 1 : -1, wide = max(0.24f, fabsf(f.k));  // đang quay đầu thì thân hẹp lại
  const int cx = (int)f.x, cy = (int)f.y;
  const float L = 28.0f * s * wide, Hh = 13.0f * s, slope = f.tilt * d;
  const int rx = max(3, (int)(L * 0.5f)), ry = (int)(Hh * 0.5f);
  const uint16_t fill = dim565(c, th.neon ? 38 : (f.backLayer ? 150 : 200));
  const float wag = sinf(f.tailPhase) * 3.2f * s;
  auto along = [&](float part) { return (int)(cx - d * L * part); };  // vị trí dọc thân, số âm là phía đầu
  auto level = [&](int x) { return (int)(cy + (x - cx) * slope); };   // giữa thân ở cột x

  // đuôi
  const int t0x = along(0.42f), t1x = along(0.95f);
  const int tyUp = (int)(level(t1x) - Hh * 0.55f + wag), tyDn = (int)(level(t1x) + Hh * 0.55f + wag);
  g.fillTriangle(t0x, level(t0x), t1x, tyUp, t1x, tyDn, fill);
  g.drawTriangle(t0x, level(t0x), t1x, tyUp, t1x, tyDn, c);

  // thân
  if (th.neon) drawBody(g, cx, cy, rx + 1, ry + 1, slope, dim565(c, 70), 0, false);
  drawBody(g, cx, cy, rx, ry, slope, c, fill, true);

  // vây lưng, vây bụng
  auto fin = [&](float a, float ya, float b, float yb) {
    const int xa = along(a), xb = along(b);
    g.drawLine(xa, (int)(level(xa) + ya), xb, (int)(level(xb) + yb), c);
  };
  fin(0.05f, -ry, 0.25f, -ry - Hh * 0.4f);
  fin(0.25f, -ry - Hh * 0.4f, 0.30f, -ry + 1);
  fin(0.04f, ry, 0.18f, ry + Hh * 0.25f);

  // miệng há khi chuẩn bị đớp mồi
  if (f.mouthOpen && wide > 0.6f) {
    const int mx = (int)(cx + d * rx), my = level(mx);
    g.fillTriangle(mx, my - 2, mx, my + 3, (int)(mx - d * 5.0f * s), my + 1, th.bgBottom);
    g.drawLine(mx, my - 2, (int)(mx - d * 4.5f * s), my + 1, c);
    g.drawLine(mx, my + 3, (int)(mx - d * 4.5f * s), my + 1, c);
  }

  // mắt
  const int er = max(1, (int)(s * 1.6f)), ex = along(-0.27f), ey = (int)(level(ex) - ry * 0.25f);
  g.fillCircle(ex, ey, er, 0xFFFF);
  if (er >= 2) g.drawPixel(ex + (int)d, ey, 0x0000);
}

void swim(Fish& f, float dt) {
  f.bobPhase += dt * 0.9f;
  f.glide += dt * 0.5f;
  f.fedPulse = max(0.0f, f.fedPulse - dt * 2);
  f.fear = max(0.0f, f.fear - dt / FEAR_S);
  f.mouthOpen = false;

  const bool settled = fabsf(f.yaw - f.want) < 0.01f;
  const int food = f.fear <= 0 ? particles::nearestFood(f.x, f.y) : -1;
  const float reach = REACH * f.size;
  float fx = 0, fy = 0;
  float goal = f.cruise * (0.7f + 0.3f * sinf(f.glide));
  float rise = clampf((f.ty - f.y) * 0.35f, -f.cruise * 0.4f, f.cruise * 0.4f);
  float ease = 1.4f;  // càng lớn càng đổi tốc độ nhanh
  if (food >= 0) {
    particles::foodPos(food, &fx, &fy);
    const float gap = (fx - (f.x + f.want * reach)) * f.want;  // mồi còn cách miệng bao xa, âm là ở phía sau
    if (settled && gap < -34) f.want = -f.want;
    goal = clampf(gap * 1.5f, -14, CHASE);  // tới gần thì chậm lại, lỡ trớn thì lùi nhẹ
    rise = clampf((fy - f.y) * 1.4f, -48, 48);
    ease = 2.4f;
    f.chasing = true;
  } else {
    if (f.chasing) decide(f);
    f.chasing = false;
    f.decideIn -= dt;
    if (f.decideIn <= 0) decide(f);
    if (settled || f.fear <= 0) {  // đang hoảng thì quay xong đã
      if (f.x > W - WALL && f.want > 0) f.want = -1;
      else if (f.x < WALL && f.want < 0) f.want = 1;
    }
    if (f.fear > 0) {
      goal += (FLEE - goal) * f.fear;
      rise = clampf((f.ty - f.y) * 1.5f, -45, 45) * f.fear + rise * (1 - f.fear);
      ease = 5;
    }
  }
  if (f.backLayer) goal *= 0.85f;
  const float blend = min(1.0f, dt * ease);
  f.v += (goal - f.v) * blend;
  f.vy += (rise - f.vy) * blend;

  const float step = dt * 2 / (f.fear > 0.3f ? TURN_S * 0.6f : TURN_S);
  f.yaw += clampf(f.want - f.yaw, -step, step);
  f.k = sinf(f.yaw * (float)HALF_PI);
  f.x = clampf(f.x + f.v * f.k * dt, MARGIN_X, W - MARGIN_X);  // đang quay thì tự chậm lại
  f.y = clampf(f.y + f.vy * dt + sinf(f.bobPhase) * 2 * dt, MIN_Y, H - MIN_Y);
  f.tilt += (clampf(f.vy / (fabsf(f.v) + 18), -0.35f, 0.35f) - f.tilt) * min(1.0f, dt * 3);
  f.tailPhase += dt * (3.2f + fabsf(f.v) * 0.09f + (settled ? 0 : 2.5f));

  const float mouthX = f.x + f.k * reach;
  if (food >= 0) {
    const float mx = fx - mouthX, my = fy - f.y, d2 = mx * mx + my * my;
    f.mouthOpen = d2 < (28 * f.size) * (28 * f.size);
    if (d2 < (10.5f * f.size) * (10.5f * f.size)) {
      particles::eatFood(food);
      particles::spawnPopup(f.x, f.y - 16, EAT_WORDS[random(0, 4)]);
      particles::spawnBurst(mouthX, f.y - 4, 3);
      f.fedPulse = 1;
      f.mouthOpen = false;
      eatEvent = true;
    }
  }
  f.bubbleIn -= dt;
  if (f.bubbleIn <= 0) {
    particles::spawnBubble(mouthX, f.y - 3, frand(1.5f, 3));
    f.bubbleIn = frand(3, 8);
  }
}

}  // namespace

void init(int w, int h) {
  W = w;
  H = h;
  eatEvent = false;
  for (int i = 0; i < count; i++) {
    Fish& f = school[i];
    f = Fish{};
    f.x = frand(MARGIN_X, W - MARGIN_X);
    f.y = frand(MIN_Y, H - 50.0f);
    f.want = f.yaw = f.k = random(0, 2) ? 1 : -1;
    f.cruise = f.v = frand(CRUISE_MIN, CRUISE_MAX);
    f.glide = frand(0, 6.28f);
    f.backLayer = i % 2 == 1;
    f.size = f.backLayer ? frand(0.75f, 0.95f) : frand(1.0f, 1.3f);
    f.tailPhase = frand(0, 6.28f);
    f.bobPhase = frand(0, 6.28f);
    f.bubbleIn = frand(2, 6);
    f.colorIdx = i;
    decide(f);
  }
}

void scareAt(float x, float y) {
  for (Fish& f : school) {
    const float dx = f.x - x, dy = f.y - y;
    if (dx * dx + dy * dy >= 95 * 95) continue;
    f.fear = 1;
    f.want = dx >= 0 ? 1 : -1;
    f.ty = deep(f.y + (dy >= 0 ? 45 : -45));
    particles::spawnBubble(f.x, f.y, frand(1.2f, 2.4f));
  }
}

bool takeEatEvent() {
  const bool e = eatEvent;
  eatEvent = false;
  return e;
}

void update(float dt) {
  for (Fish& f : school) swim(f, dt);
}

void drawBack(LGFX_Sprite& g, const Theme& th) {
  for (const Fish& f : school)
    if (f.backLayer) drawOne(g, f, th);
}

void drawFront(LGFX_Sprite& g, const Theme& th) {
  for (const Fish& f : school)
    if (!f.backLayer) drawOne(g, f, th);
}

}  // namespace fish
