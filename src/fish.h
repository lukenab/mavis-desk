#pragma once
#include "display.h"
#include "theme.h"

namespace fish {

void init(int w, int h);
void update(float dt);
void drawBack(LGFX_Sprite& g, const Theme& th);   // cá lớp xa (sau rong biển gần)
void drawFront(LGFX_Sprite& g, const Theme& th);  // cá lớp gần

// Chạm vào nước làm cá xung quanh giật mình bơi tản ra
void scareAt(float x, float y);

// true một lần sau mỗi lần có cá ăn (để nháy đèn LED)
bool takeEatEvent();

}  // namespace fish
