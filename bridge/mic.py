"""Thu âm từ mic của board qua USB."""
import time
import zlib


class Link:
    """Đọc xen kẽ dòng chữ và dữ liệu thô trên cùng cổng USB."""

    def __init__(self, board, seen=lambda line: None):
        self.board, self.seen, self.buf = board, seen, b""
        self.at = time.time()  # lần cuối nhận được gì đó từ board

    def fill(self):
        part = self.board.read(max(1, self.board.in_waiting))
        self.buf += part
        if part:
            self.at = time.time()
        else:
            time.sleep(0.005)

    def lines(self):
        """Báo các dòng đã nhận đủ cho seen(), không chờ thêm."""
        if self.board.in_waiting:
            self.fill()
        while b"\n" in self.buf:
            line, self.buf = self.buf.split(b"\n", 1)
            self.seen(line.strip())

    def wait(self, prefix, timeout):
        end = time.time() + timeout
        while time.time() < end:
            while b"\n" in self.buf:
                line, self.buf = self.buf.split(b"\n", 1)
                line = line.strip()
                if line.startswith(prefix):
                    return line
                self.seen(line)
            self.fill()
        raise TimeoutError(f"board không trả lời {prefix!r}")

    def request(self, data, prefix, tries=3):
        """Gửi rồi chờ trả lời. USB trên board đôi khi làm rơi một tin, nên không thấy thì hỏi lại;
        chỉ dùng cho lệnh gửi hai lần cũng không sao."""
        for left in reversed(range(tries)):
            self.board.write(data)
            try:
                return self.wait(prefix, 1)
            except TimeoutError:
                print("[usb] board bỏ lỡ một tin:", data[:12], flush=True)
                if not left:
                    raise
                self.lines()

    def peek(self, start):
        """PCM từ mẫu thứ start tới hiện tại (board trả tối đa 1 giây mỗi lần)."""
        for _ in range(3):
            _, at, samples, crc = self.request(f"PEEK\t{start}\n".encode(), b"CLIP").split()
            want, end = int(samples) * 2, time.time() + 1.5
            while len(self.buf) < want and time.time() < end:
                self.fill()
            data = self.buf[:want]
            if int(at) == start and len(data) == want and zlib.crc32(data) == int(crc, 16):
                self.buf = self.buf[want:]
                return data
            time.sleep(0.2)  # hỏng: bỏ hết phần đang tới rồi xin lại
            self.board.reset_input_buffer()
            self.buf = b""
        raise RuntimeError("dữ liệu thu âm bị hỏng khi truyền qua USB")

    def hear(self, start):
        """(mẫu đầu, PCM) từ mic luôn mở; None nếu board không nghe. Hỏng khi truyền thì coi như không có đoạn đó."""
        head = self.request(f"HEAR\t{start}\n".encode(), (b"CLIP", b"DEAF")).split()
        if head[0] == b"DEAF":
            return None
        at, want, end = int(head[1]), int(head[2]) * 2, time.time() + 1.5
        while len(self.buf) < want and time.time() < end:
            self.fill()
        data = self.buf[:want]
        if len(data) == want and zlib.crc32(data) == int(head[3], 16):
            self.buf = self.buf[want:]
            return at, data
        self.board.reset_input_buffer()
        self.buf = b""
        return 0, b""

    def rest(self, start):
        data = b""
        while part := self.peek(start + len(data) // 2):
            data += part
        return data


def record(board, seconds, during=None):
    link = Link(board)
    board.write(f"REC\t{seconds}\n".encode())
    if link.wait(b"REC ", 2) != b"REC OK":
        raise OSError("mic trên board chưa sẵn sàng")
    if during:
        during()
    link.wait(b"RECDONE", seconds + 3)
    return link.rest(0)
