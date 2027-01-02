"""Chờ gọi "Mavis" qua mic luôn mở của board. Tiếng chỉ nằm trong bộ nhớ; câu không có tên thì bỏ ngay, không ghi vào log."""
import queue
import re
import time
from difflib import SequenceMatcher

NAMES = ("mavis", "marvis", "mavit")
LEAD = r"^(hey|hi|hello|ok|okay|nay|e|a|oi) "
POLL = 0.25        # giây giữa hai lần xin tiếng
PAUSE = 0.7        # giây im lặng thì coi như nói xong một câu
KEEP = 16000       # byte giữ lại khi chưa có tiếng người (nửa giây), để không mất đầu câu
LONGEST = 288000   # byte, 9 giây: dài hơn thì không phải đang gọi Mavis
NAME_FIT = -4.6    # chỉ nghe được mỗi cái tên khi có gợi ý: tiếng phải khớp trên mức này, kẻo "mở cửa" cũng thành tên. Giọng thật đo được -2,8 tới -4,5; nhạc và câu khác dưới -4,9
RETRY = 5          # giây chờ khi board hoặc bộ nhận giọng có lỗi


def called(heard, fold, sound):
    """None: không gọi tên. Ngược lại là phần câu nói sau tên, có thể rỗng."""
    words = heard.split()
    plain = [fold(w) for w in words]
    skip = 1 if len(words) > 1 and re.match(LEAD, plain[0] + " ") else 0
    best, end = 0, 0
    for n in (1, 2):
        name = " ".join(plain[skip:skip + n])
        if len(words) < skip + n or not re.search(r"(s|z|x|t|c|ce|se)$", name):  # "mà vì..." không phải là tên
            continue
        r = max(SequenceMatcher(None, target, sound(name)).ratio() for target in NAMES)
        if r > best:
            best, end = r, skip + n
    if best < 0.75:
        return None
    if plain[end:end + 1] == ["oi"]:  # "Mavis ơi"
        end += 1
    return " ".join(words[end:]).strip(" ,.!?…")


def called_softly(ways, fit, fold, sound):
    """Như called(), cho các cách nghe có gợi ý tên."""
    found = [rest for heard in ways if (rest := called(heard, fold, sound)) is not None]
    rest = max(found, key=len, default=None)
    return None if rest == "" and fit < NAME_FIT else rest


class Ear:
    def __init__(self, worker):
        self.worker = worker
        self.rest()

    def rest(self, pause=0.0):
        """Bỏ mọi tiếng đang giữ, nghe lại từ đầu."""
        self.buf, self.at, self.waiting, self.skip, self.next = b"", 0, None, False, time.time() + pause
        self.began = self.heard_at = None  # lúc bắt đầu nghe thấy tiếng người: câu đang nói, câu vừa nói xong

    def poll(self, link):
        """Gọi liên tục, không chặn lâu. Trả về câu vừa nói xong, chưa xét có gọi tên hay không."""
        try:
            return self.step(link)
        except (RuntimeError, TimeoutError) as e:
            print("[gọi tên]", e, flush=True)
            self.worker.stop()
            self.rest(RETRY)

    def ask(self, op, data=b"", **cmd):
        self.worker.send(data, op=op, **cmd)
        self.waiting = op, time.time() + 40

    def step(self, link):
        if self.waiting:
            try:
                r = self.worker.replies.get_nowait()
            except queue.Empty:
                if time.time() > self.waiting[1]:
                    raise TimeoutError("bộ nhận giọng trả lời quá lâu")
                return None
            if r["id"] not in (None, self.worker.last):
                return None
            if "error" in r:
                raise RuntimeError(r["error"])
            op, self.waiting = self.waiting[0], None
            if op == "text":
                self.buf, self.heard_at, self.began = b"", self.began, None
                return r["text"] or None
            return self.judge(r["speech"], r["tail"])
        if time.time() < self.next:
            return None
        self.next = time.time() + POLL
        got = link.hear(self.at)
        if got is None:  # tắt trong Cài đặt, hoặc board đang đọc câu trả lời
            self.buf, self.at, self.skip = b"", 0, False
            return None
        at, data = got
        if at != self.at:  # board đã bỏ đoạn giữa
            self.buf = b""
        self.at = at + len(data) // 2
        self.buf += data
        if data:
            self.worker.start()
            self.ask("audio", self.buf, reset=True, n=len(self.buf))

    def judge(self, speech, tail):
        self.began = (self.began or time.time()) if speech else None
        if not speech:
            self.buf, self.skip = self.buf[-KEEP:], False
        elif tail > PAUSE:
            if self.skip:  # vừa hết một đoạn nói dài
                self.buf, self.skip = self.buf[-KEEP:], False
            else:
                self.ask("text", words={})  # không gợi ý chữ "Mavis", kẻo Whisper tự bịa ra tên
        elif self.skip or len(self.buf) > LONGEST:
            self.buf, self.skip = self.buf[-2 * KEEP:], True
