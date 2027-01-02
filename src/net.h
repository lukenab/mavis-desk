#pragma once
#include <Arduino.h>

// Nối với máy tính qua Wi-Fi. Board mở cổng TLS, chỉ máy tính giữ khóa đã trao qua dây USB mới vào được.
// Mọi việc chạy trong một tác vụ riêng ở nhân 0 nên giao diện không khựng.
namespace net {
constexpr int MAX_APS = 20;
enum Join : uint8_t { NONE, BUSY, JOINED, BAD_PASS, FAILED };

struct Ap {
  char ssid[33];
  uint8_t bars;    // 1..4
  bool open;       // không cần mật khẩu
  bool supported;  // false: mạng trường, công ty phải đăng nhập bằng tài khoản
};

void init();

// Dùng cho các màn hình nhập Wi-Fi
void scan();
bool scanning();
int count();
const Ap& ap(int i);  // chỉ đọc khi scanning() là false
void join(const char* ssid, const char* pass);
Join joinState();
String trying();  // mạng đang thử vào
void forget();
void openPortal();  // phát mạng MAVIS-Setup để nhập bằng điện thoại
bool portalOn();
const char* portalName();
const char* portalPass();
void closeSetup();  // đóng màn hình Wi-Fi: thôi phát mạng, tắt sóng nếu chưa lưu mạng nào

bool saved();
String ssid();
bool up();  // đã vào mạng
int bars();
String ip();

bool paired();
void setKey(const char* id, const char* hex);  // chỉ gọi với tin nhận qua dây USB

// Đường nối với máy tính
bool linked();
uint32_t seenMs();   // lần cuối một máy tính có khóa đúng vào được, 0 = chưa
uint32_t session();  // tăng mỗi lần có máy tính nối vào
size_t available();
size_t read(uint8_t* dst, size_t n);
size_t write(const uint8_t* src, size_t n);  // chờ tối đa 200 ms nếu bộ đệm đầy
}  // namespace net
