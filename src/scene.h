#pragma once
#include "display.h"
#include "theme.h"

// Nền nước (gradient + tia nắng + mặt nước), đá sỏi, cát, rong biển và cua đáy hồ
namespace scene {

void init(int w, int h);
void setTheme(const Theme& th);  // dựng lại bảng gradient
void update(float dt);           // cập nhật cua đáy hồ dọn thức ăn thừa
void drawBackground(LGFX_Sprite& g, const Theme& th, float t);
void drawForeground(LGFX_Sprite& g, const Theme& th, float t);  // đá + rong + cát + cua

}  // namespace scene
