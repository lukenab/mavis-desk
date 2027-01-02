#pragma once
#include "display.h"
#include "theme.h"

// Bong bóng, thức ăn, vòng sóng nước (ripple) và chữ "chomp" nổi lên khi cá ăn
namespace particles {

void init(int w, int h);
void update(float dt);
void draw(LGFX_Sprite& g, const Theme& th);

void spawnBubble(float x, float y, float r);
void spawnBurst(float x, float y, int n);
void spawnRipple(float x, float y);

// Thả n hạt thức ăn quanh vị trí x (từ mép trên xuống)
void dropFood(float x, int n);

// Trả về chỉ số thức ăn gần (x, y) nhất, -1 nếu không còn
int nearestFood(float x, float y);
// Trả về chỉ số thức ăn đã chạm đáy gần toạ độ x nhất (cho cua đáy hồ)
int nearestLandedFood(float x);
void foodPos(int i, float* x, float* y);
void eatFood(int i);

void spawnPopup(float x, float y, const char* text);

}  // namespace particles
