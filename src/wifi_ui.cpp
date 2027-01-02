#include "wifi_ui.h"

#include "kit.h"
#include "model.h"
#include "net.h"

using namespace ui;

namespace wifi_ui {
namespace {
enum Scene { CLOSED, SCANNING, LIST, KEYS, JOINING, PAIR, NO_PC, NO_JOIN, DONE, PHONE, STATUS };
enum Act {
  NOTHING, BACK, SCAN, NEXT_PAGE, USE_PHONE, SHOW, SHIFT, LAYER, MORE, DEL, JOIN, RETRY, FINISH, FORGET, CLOSE,
  PICK = 100,  // + thứ tự mạng
  TYPE = 200   // + mã ký tự
};
constexpr int PER_PAGE = 4;
constexpr uint32_t PC_MS = 25000, ASK_MS = 5000;

Scene scene = CLOSED;
int page = 0;
char ssid[33] = "", pass[64] = "";
bool showPass = false, shift = false, wrong = false, aired = false;  // aired: mạng cho điện thoại đã phát
int layer = 0;  // 0 chữ, 1 số, 2 ký hiệu
uint32_t typedMs = 0, pcMs = 0, askMs = 0, sceneMs = 0;

const char* ROWS[3][3] = {{"qwertyuiop", "asdfghjkl", "zxcvbnm"}, {"1234567890", "@#$_&-+()", "*\"':;!?"}, {"~`|=<>[]{}", "^%/\\,", ""}};

struct Hit {
  int16_t x, y, w, h, act;
};
Hit hits[56];
int hitCount = 0, pressed = NOTHING;
uint32_t pressedMs = 0;

void hit(int x, int y, int w, int h, int act) {
  if (hitCount < (int)(sizeof(hits) / sizeof(hits[0]))) hits[hitCount++] = {(int16_t)x, (int16_t)y, (int16_t)w, (int16_t)h, (int16_t)act};
}
bool down(int act) { return pressed == act && millis() - pressedMs < 130; }

void go(Scene s) {
  scene = s;
  sceneMs = millis();
}
void wipe() {
  memset(pass, 0, sizeof(pass));
  typedMs = 0;
}
void startScan() {
  page = 0;
  net::scan();
  go(SCANNING);
}
void startJoin() {
  wrong = false;
  net::join(ssid, pass);
  wipe();
  go(JOINING);
}
void findPc() {
  pcMs = stamp();
  askMs = 0;
  go(JOINING);
}

// ---- hình ----
void button(LGFX_Sprite& g, int x, int y, int w, int h, const char* s, int act, bool main = false, bool big = false) {
  const bool d = down(act);
  g.fillRoundRect(x, y, w, h, 7, d ? TEAL : main ? CORAL : LINE);
  putCenter(g, big ? f15 : f12, x + w / 2, y + h / 2 - (big ? 10 : 8), d || main ? DARK : TEXT, s);
  hit(x - 2, y - 2, w + 4, h + 4, act);
}

void chevron(LGFX_Sprite& g, int x, int y, int dir, uint16_t c) {  // dir -1: trái, +1: phải
  for (int i = 0; i < 2; i++) {
    g.drawLine(x - dir * 3 + i, y - 5, x + dir * 2 + i, y, c);
    g.drawLine(x + dir * 2 + i, y, x - dir * 3 + i, y + 5, c);
  }
}

void head(LGFX_Sprite& g, const char* title, int maxW = 250) {
  g.fillRoundRect(6, 4, 34, 26, 6, down(BACK) ? LINE : CARD);
  chevron(g, 22, 17, -1, TEXT);
  put(g, f15, 50, 7, TEXT, title, maxW);
  hit(0, 0, 46, 34, BACK);
}

void signal(LGFX_Sprite& g, int x, int y, int n, uint16_t c) {
  for (int i = 0; i < 4; i++) g.fillRect(x + i * 5, y + 12 - (i + 1) * 3, 3, (i + 1) * 3, i < n ? c : LINE);
}

void padlock(LGFX_Sprite& g, int x, int y) {
  g.drawRoundRect(x + 2, y, 6, 8, 2, DIM);
  g.fillRect(x, y + 5, 10, 7, DIM);
}

void dots(LGFX_Sprite& g, int cx, int y) {
  const int on = (millis() - sceneMs) / 300 % 3;
  for (int i = 0; i < 3; i++) g.fillCircle(cx - 16 + i * 16, y, 4, i == on ? TEAL : LINE);
}

void tick(LGFX_Sprite& g, int x, int y) {
  for (int i = 0; i < 3; i++) {
    g.drawLine(x, y + i, x + 6, y + 6 + i, GREEN);
    g.drawLine(x + 6, y + 6 + i, x + 18, y - 7 + i, GREEN);
  }
}

void message(LGFX_Sprite& g, uint16_t c, const char* title, const char* const (&lines)[4], const char* a, int actA, const char* b, int actB) {
  g.fillRoundRect(12, 34, 296, 172, 10, CARD);
  g.drawRoundRect(12, 34, 296, 172, 10, c);
  put(g, f15, 26, 48, c, title, 270);
  for (int i = 0; i < 4; i++) put(g, f12, 26, 76 + i * 18, TEXT, lines[i], 276);
  button(g, 26, 158, 130, 36, a, actA, true);
  button(g, 164, 158, 130, 36, b, actB);
}

// ---- từng màn hình ----
void drawScanning(LGFX_Sprite& g) {
  head(g, "Wi-Fi");
  waves(g, 160, 104, TEAL);
  putCenter(g, f15, 160, 122, TEXT, tr("Đang tìm mạng quanh đây", "Looking for networks"));
  dots(g, 160, 156);
  if (!net::scanning()) go(LIST);
}

int pages() { return max(1, (net::count() + PER_PAGE - 1) / PER_PAGE); }

void drawList(LGFX_Sprite& g) {
  head(g, tr("Chọn mạng", "Choose a network"), 190);
  if (pages() > 1) {
    char b[12];
    snprintf(b, sizeof(b), "%d/%d", page + 1, pages());
    putRight(g, f15, 294, 7, DIM, b);
    chevron(g, 305, 17, 1, DIM);
    hit(244, 0, 76, 34, NEXT_PAGE);
  }
  if (!net::count()) {
    putCenter(g, f15, 160, 90, TEXT, tr("Không thấy mạng nào", "No networks found"));
    putCenter(g, f12, 160, 114, DIM, tr("Mavis chỉ bắt được Wi-Fi 2.4 GHz", "Mavis can only use 2.4 GHz Wi-Fi"));
  }
  for (int i = 0; i < PER_PAGE && page * PER_PAGE + i < net::count(); i++) {
    const int k = page * PER_PAGE + i, y = 36 + i * 38;
    const net::Ap& a = net::ap(k);
    g.fillRoundRect(8, y, 304, 34, 7, down(PICK + k) ? LINE : CARD);
    signal(g, 20, y + 11, a.bars, a.supported ? TEXT : DIM);
    put(g, f15, 50, y + 7, a.supported ? TEXT : DIM, a.ssid, a.supported ? 226 : 150);
    if (!a.supported) putRight(g, f12, 300, y + 9, DIM, tr("không hỗ trợ", "unsupported"));
    else if (a.open) putRight(g, f12, 300, y + 9, DIM, tr("mở", "open"));
    else padlock(g, 290, y + 11);
    if (a.supported) hit(8, y, 304, 38, PICK + k);
  }
  button(g, 8, 194, 148, 38, tr("Tìm lại", "Search again"), SCAN);
  button(g, 164, 194, 148, 38, tr("Dùng điện thoại", "Use my phone"), USE_PHONE);
}

void keyCap(LGFX_Sprite& g, int x, int y, int w, const char* s, int act, uint16_t bg = LINE, uint16_t fg = TEXT, bool big = true) {
  const bool d = down(act);
  g.fillRoundRect(x + 1, y + 2, w - 3, 38, 6, d ? TEAL : bg);
  putCenter(g, big ? f15 : f12, x + w / 2, y + (big ? 11 : 13), d ? DARK : fg, s);
  hit(x, y, w, 42, act);
}

void drawKeys(LGFX_Sprite& g) {
  head(g, ssid);
  const int n = strlen(pass);
  g.fillRoundRect(8, 35, 226, 32, 7, CARD);
  g.drawRoundRect(8, 35, 226, 32, 7, wrong ? RED : TEAL);
  if (!n) {
    put(g, f12, 16, 43, wrong ? RED : DIM, wrong ? tr("Sai mật khẩu, gõ lại", "Wrong password, retry") : tr("Mật khẩu, từ 8 ký tự", "Password, 8 or more"));
  } else {
    constexpr int FIT = 22;
    const int from = max(0, n - FIT);
    for (int i = from; i < n; i++) {
      const int x = 16 + (i - from) * f15.adv;
      if (showPass || (i == n - 1 && millis() - typedMs < 900)) {
        const char c[2] = {pass[i], 0};
        put(g, f15, x, 41, TEXT, c);
      } else {
        g.fillCircle(x + 4, 51, 3, TEXT);
      }
    }
    if (millis() % 1000 < 550) g.fillRect(17 + (n - from) * f15.adv, 42, 2, 18, TEAL);
  }
  g.fillRoundRect(238, 35, 74, 32, 7, down(SHOW) ? TEAL : LINE);
  putCenter(g, f12, 275, 43, down(SHOW) ? DARK : TEXT, showPass ? tr("Ẩn", "Hide") : tr("Hiện", "Show"));
  hit(236, 32, 84, 37, SHOW);

  for (int r = 0; r < 3; r++) {
    const char* keys = ROWS[layer][r];
    const int k = strlen(keys), x0 = (W - k * 32) / 2;
    for (int i = 0; i < k; i++) {
      const char c[2] = {(char)(layer == 0 && shift ? toupper(keys[i]) : keys[i]), 0};
      keyCap(g, x0 + i * 32, 71 + r * 42, 32, c, TYPE + c[0]);
    }
  }
  const bool ready = n >= 8, up = layer == 0 && shift;
  if (layer == 0) keyCap(g, 0, 155, 46, "Aa", SHIFT, up ? TEXT : CARD, up ? DARK : TEXT);
  else keyCap(g, 0, 155, 46, layer == 1 ? "#+=" : "123", MORE, CARD, TEXT, false);
  keyCap(g, 274, 155, 46, tr("Xóa", "Del"), DEL, CARD, TEXT, false);
  keyCap(g, 0, 197, 62, layer == 0 ? "123" : "abc", LAYER, CARD, TEXT, false);
  keyCap(g, 62, 197, 32, ".", TYPE + '.');
  keyCap(g, 94, 197, 122, tr("dấu cách", "space"), TYPE + ' ', LINE, DIM, false);
  keyCap(g, 216, 197, 104, tr("Nối", "Join"), JOIN, ready ? CORAL : CARD, ready ? DARK : DIM);
}

// Bước 1 vào mạng, bước 2 chờ máy tính có khóa đúng nối vào
void drawJoining(LGFX_Sprite& g) {
  const net::Join j = net::joinState();
  if (!pcMs) {
    if (j == net::JOINED) findPc();
    else if (j == net::BAD_PASS) {
      strlcpy(ssid, net::trying().c_str(), sizeof(ssid));
      wrong = true;
      layer = 0;
      shift = false;
      go(KEYS);
    } else if (j == net::FAILED) go(NO_JOIN);
  } else if (!net::paired()) {
    go(PAIR);
  } else if (net::linked() || (net::seenMs() && net::seenMs() >= pcMs)) {
    go(DONE);
  } else if (millis() - pcMs > PC_MS) {
    go(NO_PC);
  } else if (net::up() && (!askMs || millis() - askMs > ASK_MS)) {  // đang cắm dây: nhờ máy tính thử nối không dây
    askMs = stamp();
    link_usb::send(("WIFI " + net::ip() + "\n").c_str());
  }
  const String name = net::trying();
  head(g, name.length() ? name.c_str() : net::ssid().c_str());
  const char* steps[2] = {tr("Vào mạng Wi-Fi", "Joining the Wi-Fi"), tr("Tìm máy tính của cậu", "Finding your PC")};
  for (int i = 0; i < 2; i++) {
    const int y = 74 + i * 50, now = pcMs ? 1 : 0;
    g.fillRoundRect(24, y, 272, 40, 8, CARD);
    put(g, f15, 40, y + 10, i <= now ? TEXT : DIM, steps[i], 200);
    if (i < now) tick(g, 262, y + 19);
    else if (i == now) dots(g, 266, y + 20);
  }
}

void drawPhone(LGFX_Sprite& g) {
  head(g, tr("Dùng điện thoại", "Use my phone"));
  if (net::joinState() != net::NONE) {  // vừa nhập xong trên điện thoại
    pcMs = 0;
    return go(JOINING);
  }
  if (!net::portalOn()) {
    if (aired || millis() - sceneMs > 5000) return go(LIST);  // hết 5 phút, hoặc không phát được mạng
    dots(g, 160, 120);
    return;
  }
  aired = true;
  const String qr = String("WIFI:T:WPA;S:") + net::portalName() + ";P:" + net::portalPass() + ";;";
  g.qrcode(qr.c_str(), 8, 42, 161, 3);
  const char* vi[] = {"1 Quét mã này", "2 Vào mạng", "", "3 Nhập Wi-Fi", "  trên trang", "  tự mở ra"};
  const char* en[] = {"1 Scan this", "2 Join", "", "3 Enter Wi-Fi", "  on the page", "  that opens"};
  for (int i = 0; i < 6; i++) put(g, f12, 180, 46 + i * 18, TEXT, tr(vi[i], en[i]), 138);
  put(g, f12, 194, 82, TEAL, net::portalName());
  put(g, f12, 180, 164, DIM, tr("Mật khẩu mạng", "Setup password"));
  put(g, f15, 180, 180, TEXT, net::portalPass());
  putCenter(g, f12, 160, 214, DIM, tr("Tự tắt sau 5 phút", "Turns off after 5 minutes"));
}

void drawStatus(LGFX_Sprite& g) {
  head(g, "Wi-Fi");
  g.fillRoundRect(8, 40, 304, 98, 10, CARD);
  signal(g, 22, 56, net::bars(), GREEN);
  put(g, f15, 52, 52, TEXT, net::ssid().c_str(), 250);
  const bool good = net::up() && net::paired() && link_usb::online();
  const char* s = !net::up()              ? tr("Chưa vào được, đang thử lại", "Not joined, trying again")
                  : !net::paired()        ? tr("Cắm dây USB một lần để ghép", "Plug in USB once to pair")
                  : link_usb::overWifi()  ? tr("Đang nối với máy tính", "Linked to your PC")
                  : link_usb::online()    ? tr("Sẵn sàng, đang dùng dây USB", "Ready, using the USB cable")
                                          : tr("Đang tìm máy tính", "Looking for your PC");
  put(g, f12, 22, 82, good ? GREEN : AMBER, s, 280);
  put(g, f12, 22, 104, DIM, tr("Cắm dây USB thì ưu tiên dùng dây", "USB is used first when plugged in"), 280);
  button(g, 8, 150, 148, 38, tr("Đổi mạng", "Other network"), SCAN);
  button(g, 164, 150, 148, 38, tr("Quên mạng này", "Forget this one"), FORGET);
}

void back() {
  switch (scene) {
    case KEYS:
    case JOINING: wipe(); return net::count() ? go(LIST) : startScan();
    case PHONE: return startScan();  // dò lại cũng là thôi phát mạng
    default: close();
  }
}

void type(char c) {
  const size_t n = strlen(pass);
  if (n + 1 >= sizeof(pass)) return;
  pass[n] = c;
  pass[n + 1] = 0;
  typedMs = millis();
  shift = wrong = false;
}

void act(int a) {
  if (a >= TYPE) return type((char)(a - TYPE));
  if (a >= PICK) {
    if (net::scanning() || a - PICK >= net::count()) return;
    const net::Ap& p = net::ap(a - PICK);
    strlcpy(ssid, p.ssid, sizeof(ssid));
    wipe();
    wrong = shift = showPass = false;
    layer = 0;
    pcMs = 0;
    return p.open ? startJoin() : go(KEYS);
  }
  switch (a) {
    case BACK: return back();
    case SCAN: return startScan();
    case NEXT_PAGE: page = (page + 1) % pages(); return;
    case USE_PHONE:
      net::openPortal();
      aired = false;
      return go(PHONE);
    case SHOW: showPass = !showPass; return;
    case SHIFT: shift = !shift; return;
    case LAYER: layer = layer ? 0 : 1; return;
    case MORE: layer = layer == 1 ? 2 : 1; return;
    case DEL:
      if (pass[0]) pass[strlen(pass) - 1] = 0;
      return;
    case JOIN:
      pcMs = 0;
      if (strlen(pass) >= 8) startJoin();
      return;
    case RETRY: return findPc();
    case FORGET:
      net::forget();
      return close();
    case FINISH:
    case CLOSE: return close();
  }
}
}  // namespace

void waves(LGFX_Sprite& g, int cx, int y, uint16_t c) {
  for (int r = 4; r <= 12; r += 4) g.fillArc(cx, y, r, r - 1, 225, 315, c);
  g.fillCircle(cx, y, 1, c);
}

bool shown() { return scene != CLOSED; }

void open() {
  pcMs = 0;
  if (net::saved()) go(STATUS);
  else startScan();
}

void close() {
  if (scene == CLOSED) return;
  wipe();
  net::closeSetup();
  go(CLOSED);
}

void draw(LGFX_Sprite& g) {
  hitCount = 0;
  switch (scene) {
    case SCANNING: return drawScanning(g);
    case LIST: return drawList(g);
    case KEYS: return drawKeys(g);
    case JOINING: return drawJoining(g);
    case PHONE: return drawPhone(g);
    case STATUS: return drawStatus(g);
    case PAIR:
      if (net::paired()) return findPc();  // vừa cắm dây, máy tính đã trao khóa
      return message(g, TEAL, tr("Ghép với máy tính", "Pair with your PC"),
                     {tr("Cắm dây USB vào máy tính một lần.", "Plug the USB cable into the PC once."),
                      tr("Mavis tự trao khóa riêng qua dây,", "Mavis shares a private key over it,"),
                      tr("nên người khác chung mạng không", "so others on this network cannot"),
                      tr("điều khiển được máy của cậu.", "control your computer.")},
                     tr("Đã cắm", "Plugged in"), RETRY, tr("Để sau", "Later"), CLOSE);
    case NO_PC:
      if (net::linked()) return go(DONE);
      return message(g, AMBER, tr("Chưa thấy máy tính", "PC not found"),
                     {tr("Wi-Fi đã vào được.", "Wi-Fi is connected."), tr("Kiểm tra giúp tôi:", "Please check that:"),
                      tr("· Máy tính đang bật, Mavis đang chạy", "· the PC is on and Mavis is running"),
                      tr("· Máy tính dùng chung mạng này", "· the PC uses this same network")},
                     tr("Thử lại", "Try again"), RETRY, tr("Đổi mạng", "Other network"), SCAN);
    case NO_JOIN:
      return message(g, AMBER, tr("Không vào được mạng", "Could not join"),
                     {tr("Mạng này không trả lời.", "The network did not respond."), tr("Kiểm tra giúp tôi:", "Please check that:"),
                      tr("· Bộ phát Wi-Fi đang bật và ở gần", "· the router is on and close by"),
                      tr("· Mạng có phát sóng 2.4 GHz", "· it offers 2.4 GHz Wi-Fi")},
                     tr("Chọn lại", "Choose again"), SCAN, tr("Để sau", "Later"), CLOSE);
    case DONE:
      waves(g, 160, 66, GREEN);
      putCenter(g, f15, 160, 84, GREEN, tr("Đã nối không dây", "Connected wirelessly"));
      putCenter(g, f12, 160, 112, TEXT, tr("Rút khỏi máy tính, cắm củ sạc là chạy.", "Unplug from the PC, use any USB charger."));
      putCenter(g, f12, 160, 130, TEXT, tr("Lần sau Mavis tự nối lại.", "Mavis reconnects by itself next time."));
      return button(g, 90, 172, 140, 38, tr("Xong", "Done"), FINISH, true, true);
    default: return;
  }
}

void tap(int x, int y) {
  for (int i = hitCount - 1; i >= 0; i--) {
    const Hit& h = hits[i];
    if (x < h.x || y < h.y || x >= h.x + h.w || y >= h.y + h.h) continue;
    pressed = h.act;
    pressedMs = millis();
    return act(h.act);
  }
}

void swipe(int dir) {
  if (scene == LIST) page = constrain(page + dir, 0, pages() - 1);
}
}  // namespace wifi_ui
