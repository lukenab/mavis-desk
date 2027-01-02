#pragma once
#include "display.h"

// Chế độ hồ cá, lấy từ dự án fish-feeding: theme, scene, fish, particles
namespace tank {
constexpr int FPS = 30, LOOKS = 2;  // giao diện 0: neon, 1: nhiều màu
void draw(LGFX_Sprite& g, int look);  // tính bước tiếp theo rồi vẽ cả khung
void tap(int x, int y);               // gần mặt nước: cho ăn, dưới nước: cá giật mình
void feed();
bool ate();  // true một lần sau mỗi lần có cá ăn, để nháy đèn
}  // namespace tank
