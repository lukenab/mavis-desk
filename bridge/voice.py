"""Nói chuyện với Mavis: thu từ mic của board, nhận giọng trên máy, trả lời từ dữ liệu có sẵn (0 token)."""
import json
import queue
import re
import subprocess
import threading
import time
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

import mavis
from mic import Link

ROOT = Path(__file__).resolve().parent.parent
PYTHON = ROOT / ".voice/env/Scripts/python.exe"
MODEL = ROOT / ".voice/whisper-turbo-ct2/model.bin"
IDLE_LIMIT = 600   # giây không dùng thì đóng mô hình, trả bộ nhớ card đồ họa
PAUSE = 0.9        # giây im lặng sau câu nói thì coi như nói xong
NO_SPEECH = 5      # giây không nghe thấy tiếng người thì thôi
HINTS = ["hạn mức", "phiên", "Mavis", "Claude"]
HELP = "Cậu thử hỏi hạn mức, hoặc hỏi phiên nào đang làm gì."


def fold(text):
    """Bỏ dấu, chữ thường, chỉ còn chữ và số."""
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", "".join(c for c in text if not unicodedata.combining(c))).split())


def sound(text):
    """Gộp các âm hay bị nghe lẫn: Nexus / Nê Sớt / Nesos."""
    text = fold(text).replace(" ", "")
    for a, b in (("ch", "j"), ("tr", "j"), ("ph", "f"), ("x", "s"), ("c", "k"), ("q", "k"), ("y", "i"), ("u", "o")):
        text = text.replace(a, b)
    return text


def find_session(heard, items):
    """Phiên được nhắc tên trong câu, kể cả khi tên bị nghe lệch."""
    words, best, score = fold(heard).split(), None, 0
    for s in items:
        name = fold(s["name"]).split()
        if len(name) >= 3:  # tên dài: cậu chỉ cần nói phần lớn các chữ
            r = sum(w in words for w in name) / len(name)
            r = r if r >= 0.5 else 0
        else:
            target, r = sound(s["name"]), 0
            for n in range(1, 5):
                for i in range(len(words) - n + 1):
                    r = max(r, SequenceMatcher(None, target, sound(" ".join(words[i:i + n]))).ratio())
            r = r if r >= 0.75 else 0
        if r > score:
            best, score = s, r
    return best


def spoken(sec):
    m = int(sec) // 60
    return "chưa tới 1 phút" if m < 1 else f"{m} phút" if m < 60 else mavis.span(sec)


def short(s):
    return mavis.clean(s["name"], 24)


def about_session(s):
    if s["state"] == mavis.IDLE:
        return f'{short(s)} đang rảnh, đã xong việc.'
    text = f"{short(s)} đang cần cậu: " if s["state"] == mavis.WAITING else f"{short(s)}: "
    text += mavis.clean(s["activity"], 55).rstrip(".") + "."
    if s["total"]:
        text += f' Bước {s["step"]}/{s["total"]}.'
    text += f' Đã làm {spoken(s["elapsed"])}.'
    if s["agents"]:
        text += f' Có {len(s["agents"])} trợ lý phụ.'
    return text


def about_usage(q, usage):
    if not usage.value:
        return "Tui chưa lấy được số hạn mức, cậu thử lại sau nhé."
    now, parts = time.time(), []
    week, five = "tuan" in q, bool(re.search(r"\b(5|nam) (gio|h)\b|\b5h\b", q))
    for key, label in (("five", "Khung 5 giờ"), ("week", "Tuần")):
        if week != five and week != (key == "week"):
            continue
        pct, reset = usage.value[key]
        if pct < 0:
            continue
        text = f"{label} còn {max(0, 100 - pct)}%"
        if reset > now:
            text += f", làm mới {when(reset, now)}"
        eta = mavis.forecast(pct, reset, mavis.WINDOWS[key], usage.fetched)[0]
        text += f", {mavis.eta_text(eta, now)} là hết." if eta > now else ", đủ dùng." if eta == 0 else "."
        parts.append(text)
    return " ".join(parts) or "Tui chưa có số hạn mức đó."


def when(reset, now):
    return "lúc " + mavis.eta_text(reset, now) if reset - now < 86400 else mavis.eta_text(reset, now)


def about_all(items, waiting_only):
    waiting = [s for s in items if s["state"] == mavis.WAITING]
    active = [s for s in items if s["state"] != mavis.IDLE]
    if waiting_only:
        return "Không có phiên nào đang cần cậu." if not waiting else \
            f'{len(waiting)} phiên cần cậu: {", ".join(map(short, waiting))}.'
    if not active:
        return f"Không có phiên nào đang chạy, {len(items)} phiên đang mở."
    text = f'{len(active)} phiên đang chạy: {", ".join(map(short, active))}.'
    return text + (f' {short(waiting[0])} đang cần cậu.' if waiting else "")


def answer(heard, items, usage):
    """(hiểu được không, câu trả lời)"""
    q = fold(heard)
    if not q:
        return False, "Tui không nghe thấy gì. Cậu chạm rồi nói lại nhé."
    if re.search(r"\b(han|hang|hanh|hen|hanh) muc\b|\busage\b|\bgioi han\b|\blam moi\b|\bdu dung\b|\bphan tram\b"
                 r"|\bkhung (5|nam)\b", q):
        return True, about_usage(q, usage)
    asks = re.search(r"\b(dang|lam gi|sao roi|the nao|toi dau|den dau|xong chua|bao lau|tien do|ra sao)\b", q)
    if asks and (s := find_session(heard, items)):
        return True, about_session(s)
    if re.search(r"\b(can|cho) (tui|toi|minh|cau|duyet)\b", q):
        return True, about_all(items, True)
    if re.search(r"\bphien\b|\bclaude\b.*\blam\b", q) and (asks or re.search(r"\b(may|bao nhieu|nao)\b", q)):
        return True, about_all(items, False)
    return False, "Tui chưa làm được việc này. " + HELP


class Worker:
    def __init__(self):
        self.proc, self.used, self.replies, self.last = None, 0, queue.Queue(), 0

    def start(self):
        self.used = time.time()
        if self.proc and self.proc.poll() is None:
            return
        self.replies = replies = queue.Queue()
        with open(ROOT / "bridge/voice.log", "w", encoding="utf-8") as log:
            self.proc = proc = subprocess.Popen(
                [str(PYTHON), "-X", "utf8", str(ROOT / "bridge/voice_worker.py")], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

        def read():
            for line in proc.stdout:
                replies.put(json.loads(line))
            replies.put(dict(error="bộ nhận giọng đã dừng", id=None))
        threading.Thread(target=read, daemon=True).start()

    def send(self, data=b"", **cmd):
        self.last += 1
        try:
            self.proc.stdin.write(json.dumps(dict(cmd, id=self.last)).encode() + b"\n" + data)
            self.proc.stdin.flush()
        except OSError as e:
            raise RuntimeError("bộ nhận giọng đã dừng") from e

    def stop(self):
        if self.proc:
            self.proc.kill()
            self.proc.wait()
            self.proc = None

    def reap(self):
        if self.proc and time.time() - self.used > IDLE_LIMIT:
            self.stop()


class Voice:
    def __init__(self):
        self.worker, self.link = Worker(), None

    def converse(self, board, tick, current, timeout=40):
        """Từ lúc board báo VOICE START tới lúc gửi câu trả lời. tick() giữ màn hình cập nhật; current() -> (items, usage)."""
        try:
            heard = self.listen(board, tick, [s["name"] for s in current()[0]], time.time() + timeout)
            if heard is None:
                return None  # cậu đã hủy
            ok, text = answer(heard, *current())
        except (RuntimeError, TimeoutError) as e:
            print("[giọng nói]", e, flush=True)
            self.worker.stop()
            heard, ok, text = "", False, "Bộ nhận giọng bị lỗi. Cậu thử lại nhé."
        board.write(mavis.encode("V", int(ok), mavis.clean(heard, 60), mavis.clean(text, 150)).encode("utf-8"))
        return heard, text

    def listen(self, board, tick, names, deadline):
        if not PYTHON.exists() or not MODEL.exists():
            raise RuntimeError("chưa cài bộ nhận giọng trong .voice")
        events = set()
        link = self.link = Link(board, events.add)
        self.worker.start()
        got, sent, busy, began = 0, False, False, time.time()

        def wait_reply():
            while time.time() < deadline:
                tick()
                link.lines()
                if b"VOICE CANCEL" in events:
                    return None
                try:
                    r = self.worker.replies.get(timeout=0.03)
                except queue.Empty:
                    continue
                if r["id"] not in (None, self.worker.last):
                    continue  # trả lời cho lần nói trước đã hủy
                if "error" in r:
                    raise RuntimeError(r["error"])
                return r
            raise TimeoutError("bộ nhận giọng trả lời quá lâu")

        while True:
            ended = b"VOICE END" in events
            data = link.rest(got) if ended else link.peek(got)
            got += len(data) // 2
            self.worker.send(data, op="audio", reset=not sent, n=len(data))
            sent = True
            r = wait_reply()
            if r is None:
                return None
            if ended:
                break
            if r["speech"] and r["tail"] > PAUSE or not r["speech"] and got > NO_SPEECH * 16000:
                board.write(b"STOP\n")
                if not r["speech"]:
                    return ""
                break
            pause = time.time() + 0.15
            while time.time() < pause:
                tick()
                link.lines()
                time.sleep(0.02)
        words = ", ".join(dict.fromkeys([n[:30] for n in names[:8]] + HINTS))
        self.worker.send(op="text", words=words)
        r = wait_reply()
        self.worker.used = time.time()
        return r and r["text"]
