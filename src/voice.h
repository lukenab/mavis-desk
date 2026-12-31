#pragma once
#include <Arduino.h>

// Một lượt nói chuyện: chạm linh vật -> thu mic -> máy tính nghe, trả lời
namespace voice {
enum State : uint8_t { OFF, LISTEN, THINK, ANSWER };

State state();
uint32_t since();  // ms ở trạng thái hiện tại
bool start();
bool think();     // máy tính nghe được cả câu qua mic luôn mở, chỉ còn chờ câu trả lời
void follow(int step);  // cậu hỏi tiếp không gọi tên. 1: đang nói, 2: nói xong, 0: hóa ra không phải câu hỏi
void keepEar();   // máy tính vừa xin nghe tiếp
bool earOpen();   // đang mở mic chờ gọi tên
void close();     // hủy khi đang nghe hoặc đang chờ, đóng câu trả lời
void clear();     // bỏ câu trả lời đang hiện, nhường chỗ cho lời nhắc
void stopMic();   // máy tính báo cậu đã nói xong
void answer(bool ok, const char* heard, const char* text);
bool maySpeak();  // cài đặt và giờ giấc cho phép đọc
bool canSpeak();  // đang có câu trả lời, lời nhắc hoặc tin báo để đọc, và được phép đọc
void poll();
extern bool ok;
extern char heard[200], text[500];
}  // namespace voice
