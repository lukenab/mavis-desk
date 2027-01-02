"""Nối với board qua Wi-Fi. Cắm dây USB thì máy tính trao cho board một khóa ngẫu nhiên; sau đó hai bên
chung mạng là tự tìm nhau và nói chuyện qua TLS bằng khóa đó, người không có khóa không nghe hay ra lệnh được."""
import ipaddress
import json
import secrets
import socket
import ssl
import threading
import time

import speech

PORT, FIND_PORT = 47820, 47821  # giống src/net.cpp
FILE = speech.VOICE_DIR / "wifi.key"
READY = hasattr(ssl.SSLContext, "set_psk_client_callback") and getattr(ssl, "HAS_PSK", False)  # Python 3.13 trở lên
CIPHER = "ECDHE-PSK-AES128-CBC-SHA256"


def load():
    """{"id", "key", "ip"}; None nếu chưa từng cắm dây để ghép."""
    try:
        return json.loads(speech.dpapi("CryptUnprotectData", FILE.read_bytes()))
    except (OSError, ValueError, RuntimeError):
        return None


def save(pair):
    FILE.parent.mkdir(exist_ok=True)
    FILE.write_bytes(speech.dpapi("CryptProtectData", json.dumps(pair).encode()))


def pair_line():
    """Lệnh trao khóa. Chỉ được gửi qua dây USB."""
    pair = load()
    if not pair:
        pair = {"id": secrets.token_hex(8), "key": secrets.token_hex(32), "ip": ""}
        save(pair)
    return f"KEY\t{pair['id']}\t{pair['key']}\n".encode()


def local_ip(text):
    """Địa chỉ trong mạng nội bộ, hoặc chuỗi rỗng."""
    try:
        ip = ipaddress.IPv4Address(text)
    except ValueError:
        return ""
    return str(ip) if ip.is_private and not ip.is_unspecified else ""


class Wireless:
    """Dùng thay cho cổng serial: chỉ những hàm mà cầu nối cần."""
    wireless = True

    def __init__(self, sock, ip):
        self.sock, self.ip, self.buf = sock, ip, b""

    @property
    def in_waiting(self):
        self.sock.settimeout(0)
        while len(self.buf) < 65536:
            try:
                part = self.sock.recv(16384)
            except (ssl.SSLWantReadError, ssl.SSLWantWriteError, BlockingIOError):
                break
            if not part:
                raise ConnectionError("board đã ngắt Wi-Fi")
            self.buf += part
        return len(self.buf)

    def read(self, n):
        if not self.buf:
            self.in_waiting
        part, self.buf = self.buf[:n], self.buf[n:]
        return part

    def write(self, data):
        self.sock.settimeout(2)
        self.sock.sendall(data)

    def reset_input_buffer(self):
        self.in_waiting
        self.buf = b""

    def close(self):
        self.sock.close()


def connect(pair, ip, timeout=3):
    """Mở đường mã hóa; lỗi (OSError) nếu không phải board đang giữ đúng khóa."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE  # hai bên nhận nhau bằng khóa chung, không dùng chứng chỉ
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    ctx.set_ciphers(CIPHER)
    ctx.set_psk_client_callback(lambda hint: (pair["id"], bytes.fromhex(pair["key"])))
    raw = socket.create_connection((ip, PORT), timeout=1.5)
    try:
        raw.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        raw.settimeout(timeout)
        return Wireless(ctx.wrap_socket(raw), ip)
    except BaseException:
        raw.close()
        raise


def discover(pair, timeout=1.0, where="255.255.255.255"):
    """Hỏi cả mạng xem board ở địa chỉ nào."""
    ask, answer = f"MAVIS? {pair['id']}".encode(), f"MAVIS! {pair['id']}".encode()
    socks = []
    try:
        ips = {a[4][0] for a in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    except OSError:
        ips = set()
    try:
        for ip in ips | {""}:  # máy có nhiều card mạng (WSL, VPN): hỏi trên từng cái
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            socks.append(s)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.setblocking(False)
            try:
                s.bind((ip, 0))
                s.sendto(ask, (where, FIND_PORT))
            except OSError:
                pass
        end = time.time() + timeout
        while time.time() < end:
            for s in socks:
                try:
                    data, peer = s.recvfrom(64)
                except OSError:  # chưa có gì
                    continue
                if data == answer:
                    return peer[0]
            time.sleep(0.02)
    finally:
        for s in socks:
            s.close()
    return ""


def remember(pair, ip):
    if pair["ip"] != ip:
        save({**pair, "ip": ip})


def find():
    """Board đang chờ trong mạng, hoặc None."""
    pair = load() if READY else None
    if not pair:
        return None
    for place in (lambda: local_ip(pair["ip"]), lambda: discover(pair)):  # thử địa chỉ lần trước cho nhanh
        if ip := place():
            try:
                board = connect(pair, ip)
            except OSError:
                continue
            remember(pair, ip)
            return board
    return None


probing = threading.Lock()


def probe(text):
    """Board đang cắm dây vừa vào Wi-Fi và báo địa chỉ: thử nối để nó biết không dây có dùng được không."""
    ip, pair = local_ip(text), load() if READY else None

    def run():
        try:
            connect(pair, ip).close()
            remember(pair, ip)
            print("[wifi] nối thử được, rút dây là tự chuyển sang không dây", flush=True)
        except OSError as e:
            print("[wifi] chưa nối được với board:", type(e).__name__, flush=True)
        finally:
            probing.release()

    if not ip or not pair or not probing.acquire(blocking=False):
        return None
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t
