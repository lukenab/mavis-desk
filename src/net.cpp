#include "net.h"

#include <DNSServer.h>
#include <Preferences.h>
#include <WebServer.h>
#include <WiFi.h>
#include <lwip/sockets.h>
#include <mbedtls/net_sockets.h>
#include <mbedtls/ssl.h>

#include "model.h"
#include "ui.h"

namespace net {
namespace {
constexpr uint16_t PORT = 47820, FIND_PORT = 47821;
constexpr uint32_t JOIN_MS = 20000, RETRY_MS = 20000, PORTAL_MS = 300000, SHAKE_MS = 6000, SILENT_MS = 10000;
constexpr char PORTAL[] = "MAVIS-Setup";

SemaphoreHandle_t mutex;  // giữ các chuỗi, khóa và hai bộ đệm dùng chung giữa hai nhân
struct Lock {
  Lock() { xSemaphoreTake(mutex, portMAX_DELAY); }
  ~Lock() { xSemaphoreGive(mutex); }
};

struct Ring {
  uint8_t* b = nullptr;
  size_t cap = 0, at = 0, n = 0;
  void init(size_t size) {
    b = (uint8_t*)ps_malloc(size);
    cap = b ? size : 0;
  }
  size_t put(const uint8_t* s, size_t m) {
    m = min(m, cap - n);
    for (size_t done = 0; done < m;) {
      const size_t to = (at + n) % cap, k = min(m - done, cap - to);
      memcpy(b + to, s + done, k);
      n += k;
      done += k;
    }
    return m;
  }
  size_t get(uint8_t* d, size_t m) {
    m = min(m, n);
    for (size_t done = 0; done < m;) {
      const size_t k = min(m - done, cap - at);
      memcpy(d + done, b + at, k);
      at = (at + k) % cap;
      n -= k;
      done += k;
    }
    return m;
  }
  void clear() { at = n = 0; }
} rx, tx;

struct Cmd {
  char op;  // s dò mạng, j vào mạng, f quên, p phát mạng, x đóng
  char ssid[33], pass[64];
};
QueueHandle_t queue;
Preferences prefs;

char mySsid[33] = "", myPass[64] = "", tried[33] = "", triedPass[64] = "";
char keyId[17] = "";
uint8_t key[32];
volatile bool hasKey = false;

Ap aps[MAX_APS];
volatile int apCount = 0;
volatile bool scanOn = false, isUp = false, portal = false;
volatile Join joining = NONE;
volatile uint8_t reason = 0;  // lý do rớt mạng gần nhất
char portalKey[10] = "";

// Chỉ tác vụ mạng dùng
bool setupOpen = false;
int scanTries = 0, badTries = 0;
uint32_t joinMs = 0, tryMs = 0, portalMs = 0, leaveMs = 0;
WebServer* web = nullptr;
DNSServer* dns = nullptr;

bool send(char op, const char* ssid = "", const char* pass = "") {
  Cmd c = {};
  c.op = op;
  strlcpy(c.ssid, ssid, sizeof(c.ssid));
  strlcpy(c.pass, pass, sizeof(c.pass));
  return xQueueSend(queue, &c, 0) == pdTRUE;
}

// ---- vào mạng ----
void connect(const char* ssid, const char* pass) {
  reason = 0;
  WiFi.begin(ssid, pass[0] ? pass : nullptr);
  tryMs = stamp();
}

void startScan() {
  if (!isUp) WiFi.disconnect();  // đang dở việc nối thì chip không dò được
  WiFi.scanNetworks(true);
}

void pollScan() {
  if (!scanOn) return;
  const int n = WiFi.scanComplete();
  if (n == WIFI_SCAN_RUNNING) return;
  if (n < 0 && ++scanTries < 3) {
    delay(200);
    return startScan();
  }
  int k = 0;
  for (int i = 0; i < n && k < MAX_APS; i++) {  // đã xếp mạnh trước
    const String name = WiFi.SSID(i);
    bool dup = name.isEmpty();
    for (int j = 0; j < k && !dup; j++) dup = name == aps[j].ssid;
    if (dup) continue;
    Ap& a = aps[k++];
    strlcpy(a.ssid, name.c_str(), sizeof(a.ssid));
    const int db = WiFi.RSSI(i);
    a.bars = db >= -55 ? 4 : db >= -67 ? 3 : db >= -77 ? 2 : 1;
    const wifi_auth_mode_t m = WiFi.encryptionType(i);
    a.open = m == WIFI_AUTH_OPEN;
    a.supported = a.open || m == WIFI_AUTH_WPA2_PSK || m == WIFI_AUTH_WPA_WPA2_PSK || m == WIFI_AUTH_WPA3_PSK ||
                  m == WIFI_AUTH_WPA2_WPA3_PSK;
  }
  WiFi.scanDelete();
  apCount = k;
  scanOn = false;
}

void stopPortal() {
  if (!portal) return;
  delete web;
  delete dns;
  web = nullptr;
  dns = nullptr;
  WiFi.softAPdisconnect(true);
  portal = false;
}

void sleepIfUnused() {
  if (!mySsid[0] && !setupOpen && joining != BUSY) WiFi.mode(WIFI_OFF);
}

void startJoin(const char* ssid, const char* pass) {
  stopPortal();
  {
    Lock l;
    strlcpy(tried, ssid, sizeof(tried));
    strlcpy(triedPass, pass, sizeof(triedPass));
  }
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  delay(100);
  isUp = false;
  badTries = 0;
  joinMs = stamp();
  connect(tried, triedPass);
}

void endJoin(Join result) {
  if (result == JOINED) {
    Lock l;
    strlcpy(mySsid, tried, sizeof(mySsid));
    strlcpy(myPass, triedPass, sizeof(myPass));
    prefs.putString("ssid", mySsid);
    prefs.putString("pass", myPass);
  } else {
    WiFi.disconnect();
  }
  memset(triedPass, 0, sizeof(triedPass));
  joining = result;
  sleepIfUnused();
}

void pollJoin() {
  isUp = WiFi.status() == WL_CONNECTED && (joining != BUSY || WiFi.SSID() == tried);
  const uint8_t why = reason;
  if (joining == BUSY && joinMs) {
    if (isUp) return endJoin(JOINED);
    if (why) {
      const bool bad = why == WIFI_REASON_4WAY_HANDSHAKE_TIMEOUT || why == WIFI_REASON_AUTH_FAIL || why == WIFI_REASON_HANDSHAKE_TIMEOUT;
      if (bad && ++badTries >= 2) return endJoin(BAD_PASS);  // sóng yếu cũng báo vậy nên thử hai lần
      delay(300);
      connect(tried, triedPass);
    }
    if (millis() - joinMs > JOIN_MS) endJoin(badTries ? BAD_PASS : FAILED);
  } else if (!isUp && mySsid[0] && !setupOpen && joining != BUSY && (!tryMs || millis() - tryMs > RETRY_MS)) {
    connect(mySsid, myPass);
  }
}

// ---- nhập bằng điện thoại ----
String escaped(const char* s) {
  String o;
  for (; *s; s++) {
    if (*s == '&') o += "&amp;";
    else if (*s == '<') o += "&lt;";
    else if (*s == '"') o += "&quot;";
    else o += *s;
  }
  return o;
}

String page(const String& body) {
  return String("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>Mavis</title><style>"
                "body{margin:0;background:#f6f4ef;color:#1f242c;font:17px/1.5 system-ui,sans-serif}main{max-width:420px;margin:auto;padding:28px 20px}"
                "h1{font-size:22px}label{display:block;margin-top:16px}select,input,button{box-sizing:border-box;width:100%;font:inherit;padding:12px;"
                "border:1px solid #8a919c;border-radius:8px;background:#fff;color:inherit}button{margin-top:24px;background:#b9532f;border:0;color:#fff}"
                "</style><main>") + body + "</main>";
}

void portalForm() {
  const bool en = ui::settings.english;
  String b = en ? "<h1>Wi-Fi for Mavis</h1><form method=post action=/save><label>Network<select name=ssid>"
                : "<h1>Wi-Fi cho Mavis</h1><form method=post action=/save><label>Mạng<select name=ssid>";
  for (int i = 0; i < apCount; i++)
    if (aps[i].supported) b += "<option>" + escaped(aps[i].ssid) + "</option>";
  b += en ? "</select></label><label>Password<input name=pass type=password maxlength=63 autocomplete=off></label><button>Save and connect</button></form>"
          : "</select></label><label>Mật khẩu<input name=pass type=password maxlength=63 autocomplete=off></label><button>Lưu và nối</button></form>";
  web->send(200, "text/html; charset=utf-8", page(b));
}

void portalSave() {
  const bool en = ui::settings.english;
  const String s = web->arg("ssid"), p = web->arg("pass");
  if (s.isEmpty() || s.length() > 32 || p.length() > 63 || (p.length() && p.length() < 8)) {
    web->send(400, "text/html; charset=utf-8",
              page(en ? "<h1>Check the password</h1><p>A Wi-Fi password has 8 to 63 characters.</p><a href=/>Back</a>"
                      : "<h1>Xem lại mật khẩu</h1><p>Mật khẩu Wi-Fi dài từ 8 đến 63 ký tự.</p><a href=/>Quay lại</a>"));
    return;
  }
  web->send(200, "text/html; charset=utf-8",
            page(en ? "<h1>Connecting</h1><p>Look at Mavis's screen for the result. You can close this page.</p>"
                    : "<h1>Đang nối</h1><p>Cậu xem kết quả trên màn hình Mavis nhé. Đóng trang này được rồi.</p>"));
  Lock l;
  strlcpy(tried, s.c_str(), sizeof(tried));
  strlcpy(triedPass, p.c_str(), sizeof(triedPass));
  leaveMs = stamp();  // để điện thoại kịp nhận trang rồi mới tắt mạng
}

void startPortal() {
  static const char pool[] = "abcdefghjkmnpqrstuvwxyz23456789";
  for (int i = 0; i < 9; i++) portalKey[i] = i == 4 ? '-' : pool[esp_random() % (sizeof(pool) - 1)];
  leaveMs = 0;
  WiFi.mode(WIFI_AP_STA);
  if (!WiFi.softAP(PORTAL, portalKey, 1, 0, 2)) return;
  delay(100);
  dns = new DNSServer();
  dns->start(53, "*", WiFi.softAPIP());  // mọi địa chỉ đều dẫn về board nên điện thoại tự mở trang
  web = new WebServer(80);
  web->on("/", HTTP_GET, portalForm);
  web->on("/save", HTTP_POST, portalSave);
  web->onNotFound([] {
    web->sendHeader("Location", "http://" + WiFi.softAPIP().toString() + "/");
    web->send(302, "text/plain", "");
  });
  web->begin();
  portalMs = stamp();
  portal = true;
}

void pollPortal() {
  if (!portal) return;
  dns->processNextRequest();
  web->handleClient();
  if (leaveMs && millis() - leaveMs > 1200) {
    leaveMs = 0;
    char s[33], p[64];
    strlcpy(s, tried, sizeof(s));
    strlcpy(p, triedPass, sizeof(p));
    joining = BUSY;
    startJoin(s, p);
    memset(p, 0, sizeof(p));
  } else if (millis() - portalMs > PORTAL_MS) {
    stopPortal();
  }
}

// ---- cổng mã hóa cho máy tính ----
enum Phase : uint8_t { IDLE, SHAKE, OPEN };
volatile Phase phase = IDLE;
volatile uint32_t okMs = 0, sessions = 0;
int door = -1, finder = -1;
uint32_t heardMs = 0;
mbedtls_ssl_config conf;
mbedtls_ssl_context ssl;
mbedtls_net_context client;
uint8_t in[2048], out[2048];
size_t outLen = 0, outAt = 0;

int listenOn(int type, uint16_t port) {
  const int fd = socket(AF_INET, type, 0);
  if (fd < 0) return -1;
  sockaddr_in a = {};
  a.sin_family = AF_INET;
  a.sin_port = htons(port);
  a.sin_addr.s_addr = INADDR_ANY;
  if (bind(fd, (sockaddr*)&a, sizeof(a)) || (type == SOCK_STREAM && ::listen(fd, 2))) {
    close(fd);
    return -1;
  }
  fcntl(fd, F_SETFL, O_NONBLOCK);
  return fd;
}

void setupTls() {
  static const int suites[] = {MBEDTLS_TLS_ECDHE_PSK_WITH_AES_128_CBC_SHA256, 0};
  mbedtls_ssl_config_init(&conf);
  mbedtls_ssl_config_defaults(&conf, MBEDTLS_SSL_IS_SERVER, MBEDTLS_SSL_TRANSPORT_STREAM, MBEDTLS_SSL_PRESET_DEFAULT);
  mbedtls_ssl_conf_rng(&conf, [](void*, unsigned char* b, size_t n) { esp_fill_random(b, n); return 0; }, nullptr);
  mbedtls_ssl_conf_ciphersuites(&conf, suites);
  mbedtls_ssl_conf_min_version(&conf, MBEDTLS_SSL_MAJOR_VERSION_3, MBEDTLS_SSL_MINOR_VERSION_3);  // TLS 1.2
}

void drop() {
  if (phase == IDLE) return;
  phase = IDLE;
  mbedtls_ssl_free(&ssl);
  mbedtls_net_free(&client);
  WiFi.setSleep(true);
}

void welcome(int fd) {
  fcntl(fd, F_SETFL, O_NONBLOCK);
  const int on = 1;
  setsockopt(fd, IPPROTO_TCP, TCP_NODELAY, &on, sizeof(on));
  mbedtls_net_init(&client);
  client.fd = fd;
  mbedtls_ssl_init(&ssl);
  phase = SHAKE;
  heardMs = millis();
  int err;
  {
    Lock l;
    err = mbedtls_ssl_conf_psk(&conf, key, sizeof(key), (const uint8_t*)keyId, strlen(keyId));
  }
  if (err || mbedtls_ssl_setup(&ssl, &conf)) return drop();  // hết bộ nhớ
  mbedtls_ssl_set_bio(&ssl, &client, mbedtls_net_send, mbedtls_net_recv, nullptr);
}

bool again(int r) { return r == MBEDTLS_ERR_SSL_WANT_READ || r == MBEDTLS_ERR_SSL_WANT_WRITE; }

void pump() {
  for (int i = 0; i < 8; i++) {
    {
      Lock l;
      if (rx.cap - rx.n < sizeof(in)) break;  // giao diện chưa kịp đọc, để TCP tự hãm
    }
    const int r = mbedtls_ssl_read(&ssl, in, sizeof(in));
    if (again(r)) break;
    if (r <= 0) return drop();
    heardMs = millis();
    Lock l;
    rx.put(in, r);
  }
  for (int i = 0; i < 8; i++) {
    if (outAt == outLen) {
      Lock l;
      outAt = 0;
      outLen = tx.get(out, sizeof(out));
    }
    if (!outLen) break;
    const int r = mbedtls_ssl_write(&ssl, out + outAt, outLen - outAt);
    if (again(r)) break;
    if (r < 0) return drop();
    outAt += r;
    if (outAt == outLen) outAt = outLen = 0;
  }
  if (millis() - heardMs > SILENT_MS) drop();
}

void pollFinder() {  // máy tính hỏi "MAVIS? <mã>" cả mạng, board trả lời để nó biết địa chỉ
  char b[40];
  sockaddr_in from;
  socklen_t len = sizeof(from);
  const int n = recvfrom(finder, b, sizeof(b) - 1, 0, (sockaddr*)&from, &len);
  if (n <= 0) return;
  b[n] = 0;
  Lock l;
  if (strncmp(b, "MAVIS? ", 7) || strcmp(b + 7, keyId)) return;
  b[5] = '!';
  sendto(finder, b, n, 0, (sockaddr*)&from, len);
}

void pollDoor() {
  if (phase == IDLE && (!isUp || !hasKey)) return;
  if (door < 0) door = listenOn(SOCK_STREAM, PORT);
  if (finder < 0) finder = listenOn(SOCK_DGRAM, FIND_PORT);
  if (finder >= 0) pollFinder();
  const int fd = door < 0 ? -1 : accept(door, nullptr, nullptr);
  if (fd >= 0) {
    if (phase == IDLE || millis() - heardMs > 3000) {  // máy tính cũ im lặng: nhường chỗ
      drop();
      welcome(fd);
    } else {
      close(fd);
    }
  }
  if (phase == SHAKE) {
    const int r = mbedtls_ssl_handshake(&ssl);
    if (!r) {
      {
        Lock l;
        rx.clear();
        tx.clear();
      }
      outAt = outLen = 0;
      heardMs = millis();
      okMs = stamp();
      sessions = sessions + 1;
      phase = OPEN;
      WiFi.setSleep(false);  // ngủ giữa chừng làm tiếng nói bị trễ
    } else if (!again(r) || millis() - heardMs > SHAKE_MS) {
      drop();
    }
  } else if (phase == OPEN) {
    pump();
  }
}

void exec(Cmd& c) {
  switch (c.op) {
    case 's':
      setupOpen = true;
      stopPortal();
      if (joining == BUSY) joining = NONE;  // cậu quay lại giữa lúc đang vào mạng
      scanTries = 0;
      WiFi.mode(WIFI_STA);
      startScan();
      break;
    case 'j':
      setupOpen = true;
      startJoin(c.ssid, c.pass);
      break;
    case 'p':
      setupOpen = true;
      stopPortal();
      startPortal();
      break;
    case 'f': {
      Lock l;
      mySsid[0] = 0;
      memset(myPass, 0, sizeof(myPass));
      prefs.remove("ssid");
      prefs.remove("pass");
      WiFi.disconnect();
      joining = NONE;
      break;
    }
    case 'x':
      setupOpen = false;
      stopPortal();
      sleepIfUnused();
      break;
  }
  memset(&c, 0, sizeof(c));
}

void run(void*) {
  WiFi.persistent(false);  // tự giữ mật khẩu trong vùng nhớ riêng, không để thư viện lưu thêm bản nữa
  WiFi.setAutoReconnect(false);
  WiFi.onEvent([](arduino_event_id_t, arduino_event_info_t info) {
    if (info.wifi_sta_disconnected.reason != WIFI_REASON_ASSOC_LEAVE) reason = info.wifi_sta_disconnected.reason;
  }, ARDUINO_EVENT_WIFI_STA_DISCONNECTED);
  setupTls();
  Cmd c;
  while (true) {
    while (xQueueReceive(queue, &c, 0)) exec(c);
    pollScan();
    pollJoin();
    pollPortal();
    pollDoor();
    delay(phase == IDLE ? 20 : 2);
  }
}
}  // namespace

void init() {
  mutex = xSemaphoreCreateMutex();
  queue = xQueueCreate(4, sizeof(Cmd));
  rx.init(32768);  // đủ một đoạn tiếng 16000 byte cộng vài gói tin
  tx.init(40960);  // đủ một giây mic cộng vài dòng chữ
  prefs.begin("mavis-net", false);
  strlcpy(mySsid, prefs.getString("ssid").c_str(), sizeof(mySsid));
  strlcpy(myPass, prefs.getString("pass").c_str(), sizeof(myPass));
  strlcpy(keyId, prefs.getString("id").c_str(), sizeof(keyId));
  hasKey = keyId[0] && prefs.getBytes("key", key, sizeof(key)) == sizeof(key);
  xTaskCreatePinnedToCore(run, "net", 12288, nullptr, 1, nullptr, 0);
}

void scan() {
  scanOn = true;
  if (!send('s')) scanOn = false;
}
bool scanning() { return scanOn; }
int count() { return apCount; }
const Ap& ap(int i) { return aps[i]; }

void join(const char* ssid, const char* pass) {
  joinMs = 0;
  joining = BUSY;
  if (!send('j', ssid, pass)) joining = FAILED;
}
Join joinState() { return joining; }
String trying() {
  Lock l;
  return tried;
}
void forget() { send('f'); }
void openPortal() {
  joining = NONE;
  portalKey[0] = 0;
  send('p');
}
bool portalOn() { return portal; }
const char* portalName() { return PORTAL; }
const char* portalPass() { return portalKey; }
void closeSetup() { send('x'); }

bool saved() { return mySsid[0]; }
String ssid() {
  Lock l;
  return mySsid;
}
bool up() { return isUp; }
int bars() {
  if (!isUp) return 0;
  const int db = WiFi.RSSI();
  return db >= -55 ? 4 : db >= -67 ? 3 : db >= -77 ? 2 : 1;
}
String ip() { return WiFi.localIP().toString(); }

bool paired() { return hasKey; }
void setKey(const char* id, const char* hex) {
  uint8_t k[sizeof(key)];
  if (strlen(hex) != 64 || !id[0] || strlen(id) >= sizeof(keyId)) return;
  for (int i = 0; i < 32; i++) {
    unsigned v;
    if (sscanf(hex + i * 2, "%2x", &v) != 1) return;
    k[i] = v;
  }
  Lock l;
  if (hasKey && !memcmp(k, key, sizeof(k)) && !strcmp(id, keyId)) return;
  memcpy(key, k, sizeof(key));
  strlcpy(keyId, id, sizeof(keyId));
  prefs.putBytes("key", key, sizeof(key));
  prefs.putString("id", keyId);
  hasKey = true;
}

bool linked() { return phase == OPEN; }
uint32_t seenMs() { return okMs; }
uint32_t session() { return sessions; }
size_t available() {
  Lock l;
  return rx.n;
}
size_t read(uint8_t* dst, size_t n) {
  Lock l;
  return rx.get(dst, n);
}
size_t write(const uint8_t* src, size_t n) {
  size_t done = 0;
  for (const uint32_t start = millis(); done < n && linked() && millis() - start < 200;) {
    {
      Lock l;
      done += tx.put(src + done, n - done);
    }
    if (done < n) delay(2);
  }
  return done;
}
}  // namespace net
