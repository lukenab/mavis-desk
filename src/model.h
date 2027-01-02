#pragma once
#include <Arduino.h>

// Mốc giờ, 0 nghĩa là chưa có. Không được lớn hơn millis(), kẻo phép trừ ra số khổng lồ
inline uint32_t stamp() { return max<uint32_t>(millis(), 1); }

// Dữ liệu nhận từ cầu nối trên máy tính (bridge/mavis.py)
enum JobState : uint8_t { JOB_IDLE = 0, JOB_BUSY = 1, JOB_WAITING = 2 };

constexpr int MAX_AGENTS = 3;

struct Agent {  // trợ lý phụ (sub agent)
  uint32_t elapsed;
  char name[200], activity[200];
};

struct Job {
  char id[12];
  JobState state;
  uint32_t elapsed;  // giây, tính tại thời điểm rxMs
  int step, total;
  char name[200], project[100], activity[350], model[24];
  int agentCount;  // tổng số đang chạy, có thể nhiều hơn MAX_AGENTS
  int agentShown;
  Agent agents[MAX_AGENTS];
};

struct Usage {
  bool valid;
  int pct;         // -1 = không có số liệu
  uint32_t reset;  // epoch, 0 = không rõ
  int64_t eta;     // dự báo lúc hết: epoch, 0 = đủ dùng, -1 = chưa đủ số liệu
  int projected;   // dự báo % lúc làm mới
};

struct Notice {
  char kind;  // 'W' chờ cậu, 'D' xong việc, 'L' hạn mức, 0 = không có
  char title[100], text[350];
  uint32_t ms;
  bool fresh;  // vừa tới, chưa phát âm báo
  bool spoken;     // máy tính sẽ nói một câu thay cho tiếng "ting"
  uint32_t askMs;  // đã xin máy tính nói lúc nào, 0 = không chờ
};

struct Reminder {  // tới giờ một việc trên Nexus, hiện tới khi cậu chạm
  bool on, silent, fresh, snooze;  // snooze: còn được nhắc lại
  uint32_t at;  // epoch, 0 = không có giờ, dùng title
  char title[100], text[350];
  uint32_t ms;
};

constexpr int MAX_PLAN = 3;
struct Plan {
  bool known;  // đã kết nối Nexus
  int today, count;
  struct { char at[20], name[130]; } rows[MAX_PLAN];
};

constexpr int MAX_JOBS = 4;

struct Model {
  Job jobs[MAX_JOBS];
  int jobCount, jobTotal;
  int active, waiting, agents;  // đếm trên mọi phiên, kể cả phiên không gửi sang
  Usage five, week;
  uint32_t usageAge, usageMs;
  uint32_t epoch, epochMs;
  int32_t tz;
  uint32_t rxMs;  // lần cuối nhận trọn một gói, 0 = chưa từng
  Notice notice;
  Reminder reminder;
  Plan plan;
};

extern Model model;

inline uint32_t nowEpoch() { return model.epoch ? model.epoch + (millis() - model.epochMs) / 1000 : 0; }

namespace link_usb {
void init();
void poll();
bool online();
bool overWifi();  // đang nối không dây
void send(const char* text);
void requestRefresh();
void sendLanguage();  // để máy tính gửi việc đang làm và thông báo đúng tiếng
}  // namespace link_usb
