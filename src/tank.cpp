#include "tank.h"

#include "fish.h"
#include "particles.h"
#include "scene.h"

namespace tank {
namespace {
constexpr int W = 320, H = 240, FEED_Y = 60;
int shown = -1;  // giao diện đang dựng, -1 = chưa mở lần nào

void setUp() {
  if (shown >= 0) return;
  randomSeed(esp_random());
  scene::init(W, H);
  particles::init(W, H);
  fish::init(W, H);
  shown = 0;
}
}  // namespace

void draw(LGFX_Sprite& g, int look) {
  static uint32_t lastMs = 0;
  static float t = 0;
  setUp();
  const Theme& th = THEMES[look % THEME_COUNT];
  if (shown != look) {
    scene::setTheme(th);
    shown = look;
  }
  const float dt = min<uint32_t>(millis() - lastMs, 100) / 1000.f;
  lastMs = millis();
  t += dt;
  scene::update(dt);
  fish::update(dt);
  particles::update(dt);
  scene::drawBackground(g, th, t);
  fish::drawBack(g, th);
  scene::drawForeground(g, th, t);
  particles::draw(g, th);
  fish::drawFront(g, th);
}

void feed() {
  setUp();
  particles::dropFood(random(70, W - 70), 10);
}

void tap(int x, int y) {
  setUp();
  if (y < FEED_Y) {
    particles::dropFood(x, 10);
    return;
  }
  particles::spawnRipple(x, y);
  particles::spawnBurst(x, y, 4);
  fish::scareAt(x, y);
}

bool ate() { return fish::takeEatEvent(); }
}  // namespace tank
