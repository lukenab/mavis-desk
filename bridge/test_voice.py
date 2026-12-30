"""python -m unittest discover -s bridge"""
import json
import queue
import time
import unittest
import zlib
from unittest import mock

import mavis
import voice


def job(name, state=mavis.BUSY, **k):
    return dict(dict(id="x", name=name, state=state, activity="Chạy test", step=4, total=6, elapsed=720, agents=[]), **k)


ITEMS = [job("Nexus", agents=[1, 2]), job("EXE201", mavis.WAITING, activity="Chờ cậu cho phép: Đẩy code"),
         job("Mavis", mavis.IDLE), job("Thêm trang đăng nhập cho web")]


def usage(five=62, week=35):
    now = time.time()
    return type("U", (), {"value": {"five": (five, int(now + 9000)), "week": (week, int(now + 4 * 86400))}, "fetched": now})


class Answers(unittest.TestCase):
    def ask(self, text, items=ITEMS, u=None):
        return voice.answer(text, items, u or usage())

    def test_usage(self):
        for q in ("Còn bao nhiêu hạn mức", "Còn bao nhiêu hành mức", "Hẹn mức còn nhiêu?"):
            ok, a = self.ask(q)
            self.assertTrue(ok and "Khung 5 giờ còn 38%" in a and "Tuần còn 65%" in a, a)
        ok, a = self.ask("Hạn mức tuần này khi nào làm mới?")
        self.assertTrue("Tuần" in a and "Khung" not in a and "làm mới" in a, a)
        self.assertNotIn("Tuần", self.ask("Khung 5 giờ còn bao nhiêu phần trăm")[1])
        none = type("U", (), {"value": None, "fetched": 0})
        self.assertIn("chưa lấy được", self.ask("còn bao nhiêu hạn mức", u=none)[1])

    def test_session_even_when_misheard(self):
        for q in ("Nexus đang làm gì", "Nê Sớt đang làm gì?", "Nesos sao rồi", "nê xớt tới đâu rồi"):
            ok, a = self.ask(q)
            self.assertTrue(ok and a.startswith("Nexus: Chạy test. Bước 4/6. Đã làm 12 phút. Có 2 trợ lý phụ."), (q, a))
        self.assertTrue(self.ask("EXE201 đang làm gì")[1].startswith("EXE201 đang cần cậu"))
        self.assertIn("đang rảnh", self.ask("Mavis sao rồi")[1])
        self.assertTrue(self.ask("trang đăng nhập đang tới đâu")[1].startswith("Thêm trang"))

    def test_lists(self):
        self.assertTrue(self.ask("Có bao nhiêu phiên đang chạy?")[1].startswith("3 phiên đang chạy: Nexus, EXE201"))
        self.assertEqual(self.ask("Phiên nào đang cần tôi")[1], "1 phiên cần cậu: EXE201.")
        self.assertIn("Không có phiên nào đang chạy", self.ask("có phiên nào đang chạy không", [ITEMS[2]])[1])

    def test_refuses_the_rest(self):
        for q in ("Chạy test cho dự án Nexus", "Hôm nay nhóm mình có việc gì trên Jira?", "Tóm tắt giúp tôi các commit hôm nay",
                  "Tắt âm báo tới 7 giờ sáng mai", "Mở nhạc đi", ""):
            self.assertFalse(self.ask(q)[0], q)


class FakeBoard:
    """Board giả: có sẵn đoạn thu, trả lời PEEK giống firmware."""

    def __init__(self, samples, corrupt=0, cancel_after=None):
        self.pcm, self.out, self.written, self.corrupt = b"\1\0" * samples, b"", b"", corrupt
        self.peeks, self.cancel_after = 0, cancel_after

    in_waiting = property(lambda s: len(s.out))

    def read(self, n):
        part, self.out = self.out[:n], self.out[n:]
        return part

    def reset_input_buffer(self):
        self.out = b""

    def write(self, data):
        self.written += data
        if data.startswith(b"PEEK"):
            self.peeks += 1
            at = int(data.split()[1])
            part = self.pcm[at * 2:at * 2 + 32000]
            crc = zlib.crc32(part) ^ (self.corrupt > 0)
            self.corrupt -= 1
            self.out += b"CLIP %d %d %08x\n" % (at, len(part) // 2, crc) + part + b"\n"
            if self.cancel_after == self.peeks:
                self.out += b"VOICE CANCEL\n"


class FakeWorker:
    def __init__(self, *replies):
        self.todo, self.replies, self.last, self.used, self.cmds, self.stopped = list(replies), queue.Queue(), 0, 0, [], False

    def start(self): pass
    def stop(self): self.stopped = True

    def send(self, data=b"", **cmd):
        self.last += 1
        self.cmds.append((cmd, len(data)))
        self.replies.put(dict(id=self.last - 1, text="cũ"))  # trả lời trễ của lần trước, phải bị bỏ qua
        if self.todo:
            self.replies.put(dict(self.todo.pop(0), id=self.last))


class Conversation(unittest.TestCase):
    def talk(self, board, *replies):
        v = voice.Voice()
        v.worker = FakeWorker(*replies)
        with mock.patch.object(voice, "PYTHON", mock.Mock(exists=lambda: True)), \
             mock.patch.object(voice, "MODEL", mock.Mock(exists=lambda: True)):
            r = v.converse(board, lambda: None, lambda: (ITEMS, usage()), timeout=3)
        return v, r, board.written.decode()

    def test_stops_after_pause_and_answers(self):
        v, r, sent = self.talk(FakeBoard(20000, corrupt=1), dict(speech=True, tail=.2), dict(speech=True, tail=1.0),
                               dict(text="Nexus đang làm gì"))
        self.assertIn("STOP\n", sent)
        self.assertIn("V\t1\tNexus đang làm gì\tNexus: Chạy test.", sent)
        self.assertEqual(sum(n for _, n in v.worker.cmds), 40000)  # đủ âm thanh, không lặp, không thiếu
        self.assertIn("Nexus", v.worker.cmds[-1][0]["words"])

    def test_silence_cancel_and_failure(self):
        _, r, sent = self.talk(FakeBoard(90000), *[dict(speech=False, tail=0)] * 9)
        self.assertIn("V\t0\t\tTui không nghe thấy gì", sent)
        _, r, sent = self.talk(FakeBoard(9000, cancel_after=1))
        self.assertTrue(r is None and "V\t" not in sent)
        v, r, sent = self.talk(FakeBoard(9000), dict(error="hết bộ nhớ"))
        self.assertTrue(v.worker.stopped and "V\t0\t\tBộ nhận giọng bị lỗi" in sent)


if __name__ == "__main__":
    unittest.main()
