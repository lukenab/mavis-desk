"""python -m unittest discover -s bridge"""
import sandbox  # noqa: F401 (phải đứng đầu)
import json
import queue
import re
import tempfile
import textwrap
import time
import unittest
import zlib
from pathlib import Path
from unittest import mock

import mavis
import voice
import wake


def job(name, state=mavis.BUSY, **k):
    return dict(dict(id="x", name=name, state=state, activity="Chạy lệnh: Chạy test", step=4, total=6, elapsed=720, agents=[]), **k)


ITEMS = [job("Nexus", agents=[1, 2]), job("EXE201", mavis.WAITING, activity="Chờ cậu cho phép: Đẩy code"),
         job("Mavis", mavis.IDLE), job("Thêm trang đăng nhập cho web")]


def usage(five=62, week=35):
    now = time.time()
    return type("U", (), {"value": {"five": (five, int(now + 9000)), "week": (week, int(now + 4 * 86400))}, "fetched": now})


def setUpModule():  # không đụng tới trí nhớ thật của cậu
    folder = tempfile.TemporaryDirectory()
    unittest.addModuleCleanup(folder.cleanup)
    patch = mock.patch.object(voice.memory, "FILE", Path(folder.name) / "memory.json")
    patch.start()
    unittest.addModuleCleanup(patch.stop)


class Answers(unittest.TestCase):
    def ask(self, text, items=ITEMS, u=None):
        return voice.answer(text, items, u or usage())

    def test_usage(self):
        for q in ("Còn bao nhiêu hạn mức", "Còn bao nhiêu hành mức", "Hẹn mức còn nhiêu?"):
            ok, a, said = self.ask(q)
            self.assertTrue(ok and a == said == "38 percent left, sir, and 65 for the week.", a)
        a = self.ask("Hạn mức tuần này khi nào làm mới?")[1]
        self.assertRegex(a, r"^(On \w+|At) [^ ]+, sir\.$")
        self.assertRegex(self.ask("Khung 5 giờ còn bao nhiêu phần trăm")[1], r"^38 percent left, sir, gone by [^.]+\.$")
        self.assertIn("Spent until", self.ask("Khung 5 giờ còn bao nhiêu phần trăm", u=usage(100))[1])
        none = type("U", (), {"value": None, "fetched": 0})
        self.assertIn("No figures", self.ask("còn bao nhiêu hạn mức", u=none)[1])

    def test_talk_about_yourself_is_not_a_work_question(self):
        for q in ("Hôm nay tôi buồn, bạn có giúp gì cho tôi được không?", "Kể cho tôi nghe một câu chuyện cười",
                  "Tôi cần cậu giúp một chuyện", "I need my coffee", "20 phần trăm của 50 là bao nhiêu"):
            self.assertFalse(self.ask(q)[0], q)
        for q in ("Phiên nào đang cần tôi", "Có gì đang chờ tôi không", "Có gì chờ tôi duyệt không", "Does anything need me?"):
            self.assertIn("EXE201 is awaiting", self.ask(q)[1], q)

    def test_session_even_when_misheard(self):
        for q in ("Nexus đang làm gì", "Nê Sớt đang làm gì?", "Nesos sao rồi", "nê xớt tới đâu rồi"):
            self.assertEqual(self.ask(q)[1], "Nexus is running its tests, sir. Step 4 of 6.", q)
        self.assertIn("EXE201 is awaiting your approval", self.ask("EXE201 đang làm gì")[1])
        self.assertIn("Mavis", self.ask("Mavis sao rồi")[1])

    def test_english_questions(self):
        for q, want in (("How much of my limit is left?", "38 percent left, sir, and 65 for the week."),
                        ("Hey Mavis, what's my usage?", "65 for the week"),
                        ("How much do I have left this week?", "65 percent"),
                        ("When does the five-hour window reset?", ", sir."),
                        ("When does my 5-hour limit reset?", ", sir."),
                        ("What is Nexus doing?", "Nexus is running its tests"),
                        ("How's Nexus going?", "Nexus is running its tests"),
                        ("Is EXE 201 done yet?", "EXE201 is awaiting your approval"),
                        ("How many sessions are running?", "Three running"),
                        ("Mavis, what's running?", "Three running"),
                        ("What's going on?", "Three running"),
                        ("Does anything need me?", "EXE201 is awaiting"),
                        ("Which session is waiting for me?", "EXE201 is awaiting")):
            ok, a, _ = self.ask(q)
            self.assertTrue(ok and want in a, (q, a))
        for q in ("Run the tests for Nexus", "What's the weather like today?", "Tell me a joke", "Start a new session",
                  "Reset my computer", "Who are you?"):
            self.assertFalse(self.ask(q)[0], q)

    def test_vietnamese_names_and_details_are_not_sent_out(self):
        _, shown, said = self.ask("trang đăng nhập đang tới đâu")
        self.assertTrue(shown.startswith("Thêm trang") and said.startswith("That session is"), (shown, said))
        secret = [job("Sửa lỗi", activity="Chạy lệnh: deploy bi-mat"), job("Nexus", activity="Sửa bi-mat.py")]
        for q in ("Có bao nhiêu phiên đang chạy", "Nexus đang làm gì", "sửa lỗi đang tới đâu"):
            _, shown, said = self.ask(q, secret)
            self.assertTrue(said.isascii() and "bi-mat" not in shown + said, (shown, said))

    def test_lists(self):
        self.assertEqual(self.ask("Có bao nhiêu phiên đang chạy?")[1],
                         "Three running, sir. EXE201 needs you.")
        self.assertEqual(self.ask("Phiên nào đang cần tôi")[1],
                         "EXE201 is awaiting your approval, sir.")
        self.assertEqual(self.ask("Có bao nhiêu phiên đang chạy", [ITEMS[0], ITEMS[3]])[2],
                         "Two running, sir: Nexus and one other.")
        self.assertRegex(self.ask("có phiên nào đang chạy không", [ITEMS[2]])[1], "quiet|Nothing")

    def test_fits_the_screen(self):
        long = "Một cái tên phiên dài hơn hai mươi bốn chữ"
        cases = [[job(long, st, agents=[1, 2], activity=a, elapsed=90000)] * n for n in (1, 2, 5)
                 for st in (mavis.BUSY, mavis.WAITING, mavis.IDLE) for a in ("Chờ cậu duyệt kế hoạch", "Chạy nền: x", "?")]
        for _ in range(8):
            for q in ("còn bao nhiêu hạn mức", "hạn mức làm mới lúc nào", "hạn mức tuần này", "khung 5 giờ còn mấy phần trăm"):
                for five in (0, 10, 38, 95, 100):
                    a = self.ask(q, u=usage(five, 95))[1]
                    self.assertLessEqual(len(textwrap.wrap(a, 28)), 4, a)
            for items in cases:
                for q in (long + " đang làm gì", "phiên nào cần tui", "có bao nhiêu phiên đang chạy", "mở nhạc đi", ""):
                    a = self.ask(q, items)[1]
                    self.assertLessEqual(len(textwrap.wrap(a, 28)), 4, a)

    def test_date_and_time(self):
        hour, date = r"It's \d\d:\d\d, sir\.", r"[A-Z]\w+day, [A-Z]\w+ \d+, sir\."
        both = r"It's \d\d:\d\d, sir\. [A-Z]\w+day, [A-Z]\w+ \d+\."
        for want, asked in ((hour, ("What time is it?", "Mavis, what's the time?", "Can you tell me the time please?", "Mấy giờ rồi?",
                                    "Bây giờ là mấy giờ")),
                            (date, ("What day is it today?", "What's the date?", "What's today's date?", "Hôm nay là thứ mấy?",
                                    "Hôm nay ngày bao nhiêu", "What day is tomorrow?", "Ngày mai là thứ mấy")),
                            (both, ("Ngày giờ hôm nay", "What is the date and time?"))):
            for q in asked:
                ok, a, _ = self.ask(q)
                self.assertTrue(ok, q)
                self.assertRegex(a, f"^{want}$", q)
        for q in ("What time is it in Tokyo?", "Mấy giờ họp nhóm?", "What time is the meeting?", "Bây giờ", "Tell me"):
            self.assertFalse(self.ask(q)[0], q)
        self.assertRegex(self.ask("When does my limit reset today?")[1], "^At |^On ")
        at = voice.butler.datetime(2026, 12, 31, 15, 5)
        self.assertEqual(voice.butler.clock(True, True, now=at), ("It's 15:05, sir. Thursday, December 31.",
                                                                 "It's 3:05 PM, sir. Thursday, December 31."))
        self.assertEqual(voice.butler.clock(False, True, 1, at)[0], "Friday, January 1, sir.")
        self.assertEqual(voice.butler.clock(True, False, now=at.replace(hour=0, minute=0))[1], "It's 12 AM, sir.")

    def test_refuses_the_rest(self):
        for q in ("Chạy test cho dự án Nexus", "Hôm nay nhóm mình có việc gì trên Jira?", "Tóm tắt giúp tôi các commit hôm nay",
                  "Tắt âm báo tới 7 giờ sáng mai", "Mở nhạc đi", ""):
            self.assertFalse(self.ask(q)[0], q)


class FakeBoard:
    """Board giả: có sẵn đoạn thu, trả lời PEEK giống firmware."""

    def __init__(self, samples, corrupt=0, cancel_after=None, muted=False, damage=0, hush_at=None):
        self.pcm, self.out, self.written, self.corrupt = b"\1\0" * samples, b"", b"", corrupt
        self.peeks, self.cancel_after = 0, cancel_after
        self.muted, self.damage, self.hush_at, self.heard = muted, damage, hush_at, b""
        self.said, self.lose = [], 0

    in_waiting = property(lambda s: len(s.out))

    def read(self, n):
        part, self.out = self.out[:n], self.out[n:]
        return part

    def reset_input_buffer(self):
        self.out = b""

    def write(self, data):
        self.written += data
        if data.startswith(b"HEAR"):
            if self.lose:
                self.lose -= 1
                return
            at = int(data.split()[1])
            part, self.said = (self.said[0], self.said[1:]) if self.said else (b"", [])
            self.out += b"DEAF\n" if part is None else b"CLIP %d %d %08x\n" % (at, len(part) // 2, zlib.crc32(part)) + part + b"\n"
        if data.startswith(b"CALL"):
            self.out += b"CALL OK\n" + (b"VOICE START\n" if data == b"CALL\t0\n" else b"")
        if data.startswith(b"SAY"):
            self.out += b"SAY NO\n" if self.muted else b"SAY OK\n"
        if data.startswith(b"W\t"):
            head, part = data.split(b"\n", 1)
            at, n, crc = head.split(b"\t")[1:]
            if self.damage:
                self.damage -= 1
            elif int(at) * 2 == len(self.heard) and len(part) == int(n) * 2 and zlib.crc32(part) == int(crc, 16):
                self.heard += part
            stop = self.hush_at is not None and len(self.heard) >= self.hush_at
            self.out += b"HUSH\nVOICE START\nW STOP\n" if stop else b"W %d\n" % (len(self.heard) // 2)
        if data.startswith(b"PEEK"):
            self.peeks += 1
            at = int(data.split()[1])
            part = self.pcm[at * 2:at * 2 + 32000]
            crc = zlib.crc32(part) ^ (self.corrupt > 0)
            self.corrupt -= 1
            self.out += b"CLIP %d %d %08x\n" % (at, len(part) // 2, crc) + part + b"\n"
            if self.cancel_after == self.peeks:
                self.out += b"VOICE CANCEL\n"


class FakeBrain:
    def __init__(self, *answers):
        self.answers, self.asked = list(answers), []

    def start(self): pass
    def stop(self): pass

    def ask(self, question, cancelled, named=True, records=""):
        self.asked.append(question)
        self.records = records
        self.named = named
        if cancelled():
            return None
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        return a


class FakeWorker:
    proc = True

    def __init__(self, *replies):
        self.todo, self.replies, self.last, self.used, self.cmds, self.stopped = list(replies), queue.Queue(), 0, 0, [], False

    def start(self): pass
    def stop(self): self.stopped = True

    def send(self, data=b"", **cmd):
        self.last += 1
        self.cmds.append((cmd, len(data)))
        if cmd["op"] == "command":  # không khớp lệnh nào
            return self.replies.put(dict(id=self.last, text=""))
        if cmd["op"] == "name" and "ways" not in (self.todo or [{}])[0]:  # bài kiểm tra không nói gì: vẫn không ra tên
            return self.replies.put(dict(id=self.last, ways=[], fit=-99.0))
        self.replies.put(dict(id=self.last - 1, text="cũ"))  # trả lời trễ của lần trước, phải bị bỏ qua
        if self.todo:
            self.replies.put(dict(self.todo.pop(0), id=self.last))


class Conversation(unittest.TestCase):
    def talk(self, board, *replies, say=RuntimeError("mất mạng"), brain=(), used=62):
        v = voice.Voice()
        v.worker, v.brain = FakeWorker(*replies), FakeBrain(*brain)
        with mock.patch.object(voice, "PYTHON", mock.Mock(exists=lambda: True)), \
             mock.patch.object(voice, "MODEL", mock.Mock(exists=lambda: True)), \
             mock.patch.object(voice.speech, "KEY_FILE", mock.Mock(exists=lambda: True)), \
             mock.patch.object(voice.speech, "say", side_effect=[say]) as self.made:
            r = v.converse(board, lambda: None, lambda: (ITEMS, usage(used)), timeout=3)
        return v, r, board.written.decode(errors="replace")

    def test_stops_after_pause_and_answers(self):
        v, r, sent = self.talk(FakeBoard(20000, corrupt=1), dict(speech=True, tail=.2), dict(speech=True, tail=1.0),
                               dict(text="Nexus đang làm gì"))
        self.assertIn("STOP\n", sent)
        self.assertIn("V\t1\tNexus đang làm gì\tNexus is running its tests, sir.", sent)
        self.assertEqual(sum(n for _, n in v.worker.cmds), 40000)  # đủ âm thanh, không lặp, không thiếu
        self.assertIn("Nexus", v.worker.cmds[-1][0]["words"]["en"])

    def test_silence_cancel_and_failure(self):
        _, r, sent = self.talk(FakeBoard(90000), *[dict(speech=False, tail=0)] * 9)
        self.assertIn("V\t0\t\tI heard nothing", sent)
        _, r, sent = self.talk(FakeBoard(9000, cancel_after=1))
        self.assertTrue(r is None and "V\t" not in sent)
        v, r, sent = self.talk(FakeBoard(9000), dict(error="hết bộ nhớ"))
        self.assertTrue(v.worker.stopped and "V\t0\t\tMy hearing failed" in sent)

    def test_asks_haiku_only_when_needed(self):
        def ask(text, *brain, **kw):
            v, r, sent = self.talk(FakeBoard(9000), dict(speech=True, tail=1.0), dict(text=text), brain=brain, **kw)
            return v.brain.asked, sent
        asked, sent = ask("Thủ đô của Úc là gì?", "Canberra, sir.")
        self.assertEqual(asked, ["Thủ đô của Úc là gì?"])
        self.assertIn("V\t1\tThủ đô của Úc là gì?\tCanberra, sir.", sent)
        for q in ("Nexus đang làm gì", "Còn bao nhiêu hạn mức", "What time is it?", "Uh.", ""):
            self.assertEqual(ask(q)[0], [], q)
        self.assertIn("V\t0\tTell me a joke\tI cannot reach Claude", ask("Tell me a joke", TimeoutError("lâu"))[1])
        asked, sent = ask("Tell me a joke", used=91)
        self.assertTrue(asked == [] and "Your Claude limit is nearly spent, sir. Ask me that after " in sent, sent)

    def test_remembers(self):
        voice.memory.FILE.unlink(missing_ok=True)
        v, r, sent = self.talk(FakeBoard(9000), dict(speech=True, tail=1.0), dict(text="Mavis, remember that my exam is on Friday."))
        self.assertTrue("Noted, sir." in sent and not v.brain.asked)
        v, r, sent = self.talk(FakeBoard(9000), dict(speech=True, tail=1.0), dict(text="When is my exam?"), brain=["Friday, sir."])
        self.assertIn("my exam is on Friday", v.brain.records)
        v, r, sent = self.talk(FakeBoard(9000), dict(speech=True, tail=1.0), dict(text="What did I ask about my limit yesterday?"),
                               brain=["Nothing, sir."])
        self.assertEqual(len(v.brain.asked), 1)  # hỏi chuyện cũ, không phải hỏi hạn mức
        self.assertEqual([t["q"] for t in v.memory.data["talk"]], ["When is my exam?", "What did I ask about my limit yesterday?"])

    def test_reads_answer_aloud(self):
        pcm = bytes(range(256)) * 200  # 51200 byte = 4 đoạn, đoạn cuối lẻ
        ask = dict(speech=True, tail=1.0), dict(text="Nexus đang làm gì")
        board = FakeBoard(9000, damage=2)
        v, _, _ = self.talk(board, *ask, say=pcm)
        self.assertEqual(board.heard, pcm)  # hỏng 2 lần vẫn đủ, đúng thứ tự
        self.assertFalse(v.again)
        board = FakeBoard(9000, muted=True)
        self.talk(board, *ask, say=pcm)
        self.assertEqual((board.heard, self.made.call_count), (b"", 0))  # tắt đọc thì không tốn credit
        board = FakeBoard(9000, hush_at=16000)
        v, _, _ = self.talk(board, *ask, say=pcm)
        self.assertTrue(len(board.heard) == 16000 and v.again)  # chạm giữa chừng rồi hỏi câu mới
        self.assertIn("V\t1", self.talk(FakeBoard(9000), *ask)[2])  # mất mạng: vẫn có chữ



class JobDone(unittest.TestCase):
    def announce(self, v, board, say=b"\1\0" * 9000):
        v.attach(board)
        with mock.patch.object(voice.speech, "KEY_FILE", mock.Mock(exists=lambda: True)), \
             mock.patch.object(voice.speech, "say", side_effect=[say]) as made:
            v.announce(board, lambda: None)
        return made

    def test_speaks_once_when_board_asks(self):
        v, board = voice.Voice(), FakeBoard(0)
        v.done = [(time.time(), 30)]
        self.assertEqual(self.announce(v, board).call_count, 0)  # board chưa xin
        v.events.add(b"NOTICE")
        made = self.announce(v, board)
        self.assertEqual(made.call_args[0][1], voice.speech.LINES)
        self.assertEqual((board.heard, v.done, v.said), (b"\1\0" * 9000, [], made.call_args[0][0]))
        self.assertEqual(self.announce(v, board).call_count, 0)

    @mock.patch.object(mavis.english, "on", True)
    def test_counts_only_recent_jobs(self):
        v, now = voice.Voice(), time.time()
        for done, many in (([(now, 30), (now, 40)], True), ([(now - 500, 30), (now, 40)], False)):
            v.done = done
            v.link = None
            v.events.add(b"NOTICE")
            board = FakeBoard(0)
            v.attach(board)
            v.events.add(b"NOTICE")
            text = self.announce(v, board).call_args[0][0]
            self.assertEqual(text == voice.butler.DONE_MANY, many)

    def test_lets_a_speaker_finish_first(self):
        v, board = voice.Voice(), FakeBoard(0)
        v.attach(board)
        v.events.add(b"NOTICE")
        v.ear.began = time.time()
        self.assertEqual(self.announce(v, board).call_count, 0)
        self.assertIn(b"NOTICE", v.events)
        v.asked -= voice.POLITE + 1
        self.assertEqual(self.announce(v, board).call_count, 1)

    def test_failure_leaves_it_to_the_board(self):
        for board, say in ((FakeBoard(0, muted=True), b"\1\0"), (FakeBoard(0), RuntimeError("mất mạng"))):
            v = voice.Voice()
            v.attach(board)
            v.done = [(time.time(), 30)]
            v.events.add(b"NOTICE")
            self.announce(v, board, say)
            self.assertEqual((board.heard, len(v.done), v.events & {b"NOTICE"}), (b"", 1, set()))

    def test_lines(self):
        b = voice.butler
        self.assertEqual([b.finished([9, 9], 10), b.finished([1500], 10), b.finished([9], 23), b.finished([9], 4)],
                         [b.DONE_MANY, b.DONE_LONG, b.DONE_LATE, b.DONE_LATE])
        said, last = [], ""
        for _ in range(3000):
            line = b.finished([9], 10, last)
            self.assertNotEqual(line, last)
            said.append(line)
            last = line
        self.assertEqual(set(said), set(b.DONE + b.DONE_WRY))
        self.assertTrue(400 < sum(x in b.DONE_WRY for x in said) < 800)
        self.assertNotEqual(b.finished([1500], 23, b.DONE_LONG), b.DONE_LONG)


class Calling(unittest.TestCase):
    def test_name(self):
        for heard, rest in (("Mavis, what is Nexus doing?", "what is Nexus doing"), ("Hey Mavis.", ""), ("Marvis ơi", ""),
                            ("Mavis ơi, còn bao nhiêu hạn mức?", "còn bao nhiêu hạn mức"), ("Ma vít còn bao nhiêu hạn mức", "còn bao nhiêu hạn mức"),
                            ("What is Nexus doing?", None), ("I told Mavis to do it", None), ("Mà vì sao lại thế", None),
                            ("Maybe later", None), ("Mai mình họp nhóm nhé", None), ("Movies are fun", None), ("Thank you.", None),
                            ("Mình đi ăn", None), ("Máy tính chậm quá", None), ("Mắc quá", None), ("Mavis", ""), ("", None)):
            self.assertEqual(wake.called(heard, voice.fold, voice.sound), rest, heard)

    def hear(self, said, *replies, polls=12, follow=0.0, extra=0, haiku="Canberra, sir.", offered=False, **board):
        v, board = voice.Voice(), FakeBoard(0, **(board or dict(muted=True)))
        v.worker = v.ear.worker = FakeWorker(*replies)
        v.brain = self.brain = FakeBrain(haiku)
        v.follow, v.extra, v.offered = time.time() + follow, extra, offered
        board.said = said
        v.attach(board)
        with mock.patch.object(voice, "PYTHON", mock.Mock(exists=lambda: True)), \
             mock.patch.object(voice, "MODEL", mock.Mock(exists=lambda: True)), \
             mock.patch.object(voice.speech, "KEY_FILE", mock.Mock(exists=lambda: True)), \
             mock.patch.object(voice.speech, "say", return_value=bytes(9600)), \
             mock.patch.object(wake, "POLL", 0):
            for _ in range(polls):
                v.overhear(board, lambda: None, lambda: (ITEMS, usage()))
        return v, board.written.decode(errors="replace")

    def test_whole_question_after_name(self):
        part = bytes(8000)
        _, sent = self.hear([part] * 3, dict(speech=True, tail=.1), dict(speech=True, tail=.9),
                            dict(text="Mavis, what is Nesos doing?"), dict(text="Mavis, what is Nexus doing?"))
        self.assertIn("CALL\t1\n", sent)
        self.assertIn("V\t1\twhat is Nexus doing\tNexus is running its tests, sir.", sent)
        self.assertEqual(sent.count("CALL"), 1)
        _, sent = self.hear([part], dict(speech=True, tail=.9), dict(text="Mavis sao rồi?"), dict(text="Mavis sao rồi?"))
        self.assertRegex(sent, "V\t1\t.*Mavis (is done|has finished), sir")  # phiên cũng tên Mavis

    def test_name_alone_opens_mic(self):
        v, sent = self.hear([bytes(8000)], dict(speech=True, tail=.9), dict(text="Mavis!"))
        self.assertRegex(sent, r"(?s)CALL\t1\n.*V\t1\tMavis\t[^\n]*sir[^\n]*\?\n.*CALL\t0\n")  # hỏi trước, mở mic sau
        self.assertTrue(v.again)
        began = time.time()
        _, sent = self.hear([bytes(8000)], dict(speech=True, tail=.9), dict(text="Mavis!"), muted=False)
        self.assertGreater(sent.index("CALL\t0"), sent.index("W\t0"))
        self.assertGreater(time.time() - began, 0.2)  # chờ đọc xong 0,3 giây, trừ 0,1
        _, sent = self.hear([bytes(8000)], dict(speech=True, tail=.9), dict(text="Mavis!"), hush_at=0)
        self.assertNotIn("CALL\t0", sent)  # chạm để đóng thì không mở mic

    def test_follow_up_without_name(self):
        def say(text, **kw):
            return self.hear([bytes(8000)], dict(speech=True, tail=.9), dict(text=text), dict(text=text), **kw)
        v, sent = say("And how many people live there?", follow=5)
        self.assertIn("V\t1\tAnd how many people live there?\tCanberra, sir.", sent)
        self.assertFalse(self.brain.named)
        self.assertLess(sent.index("NEXT\t2\n"), sent.index("CALL\t1\n"))
        self.assertTrue(v.extra == 1 and v.follow > time.time() + 4)
        v, sent = say("What is Nexus doing?", follow=5)
        self.assertTrue("Nexus is running its tests" in sent and not self.brain.asked)
        for text, kw in (("What is Nexus doing?", dict(follow=-1)),        # đã quá 5 giây
                         ("Mai mình họp nhóm nhé", dict(follow=5, haiku="")),  # Haiku thấy không phải nói với Mavis
                         ("Thank you.", dict(follow=5)), ("OK thanks.", dict(follow=5)), ("Cảm ơn nhé", dict(follow=5))):
            v, sent = say(text, **kw)
            self.assertNotIn("CALL", sent, text)
            self.assertEqual(re.findall(r"NEXT\t(\d)", sent), ["2", "0"] if kw["follow"] > 0 else [], text)
            self.assertLess(v.follow, time.time())
        v, sent = say("Ừ.", follow=5)
        self.assertTrue("CALL" not in sent and v.follow > time.time() + 4)
        v, sent = say("Có.", follow=5, offered=True)  # Mavis vừa hỏi "mở nhạc nhé?"
        self.assertTrue("V\t1\tCó." in sent and not self.brain.named)
        v, sent = say("Tell me more please", follow=5, extra=voice.FOLLOW_MAX - 1)
        self.assertTrue("V\t1" in sent and v.follow == 0)  # đủ số câu, phải gọi tên lại
        for q in ("Thanks for what?", "How good is it?", "OK, what about France?", "Còn nước Pháp thì sao"):
            self.assertFalse(voice.ends_talk(q), q)
        for q in ("Thank you, Mavis.", "OK thanks", "That's all", "Thôi được rồi", "Cảm ơn các bạn"):
            self.assertTrue(voice.ends_talk(q), q)

    def test_sums_are_worked_out_on_the_pc(self):
        def say(text, **kw):
            return self.hear([bytes(8000)], dict(speech=True, tail=.9), dict(text=text), dict(text=text), **kw)
        _, sent = say("Mavis, 4729 nhân 863 bằng mấy?")
        self.assertTrue("4.729 × 863 = 4.081.127" in sent and not self.brain.asked, sent)
        _, sent = say("Mavis, lãi kép của tôi được bao nhiêu", haiku="CALC 50000000*1.06**5")
        self.assertIn("= 66.911.278,88", sent)

    def test_screen_shows_listening_at_once(self):
        _, sent = self.hear([bytes(8000)] * 3, dict(speech=True, tail=.1), dict(speech=True, tail=.1), dict(speech=False, tail=0), follow=5)
        self.assertEqual(re.findall(r"NEXT\t(\d)", sent), ["1", "0"])  # tiếng động ngắn: hiện lại câu trả lời
        _, sent = self.hear([bytes(8000)] * 3, dict(speech=True, tail=.1), dict(speech=True, tail=.1), dict(speech=False, tail=0))
        self.assertNotIn("NEXT", sent)  # ngoài 5 giây thì màn hình yên

    def test_second_listen_with_the_name_as_a_hint(self):
        soft = lambda *ways, fit=-2.0: self.hear([bytes(8000)], dict(speech=True, tail=.9), dict(text="May live."),
                                                 dict(ways=list(ways), fit=fit), dict(text="Mavis, what is Nexus doing?"))
        v, sent = soft("Baby", "Mavis, what is Nexus")
        self.assertIn("V\t1\twhat is Nexus doing\tNexus is running its tests, sir.", sent)
        self.assertEqual([c["op"] for c, _ in v.worker.cmds], ["audio", "text", "name", "text"])
        self.assertRegex(soft("Mavis", "Mavis")[1], r"V\t1\tMavis\t")
        for ways, fit in ((("Mavis", "Mavis"), -5.5), (("Baby", "Mavis, what is Nexus"), -4.9), (("Mattress", "Mattress"), -1.0), ((), -99.0)):
            self.assertNotIn("CALL", soft(*ways, fit=fit)[1], ways)

    def test_lost_reply_is_asked_again(self):
        board = FakeBoard(0)
        board.said, board.lose = [bytes(8000)], 1
        with mock.patch.object(voice.Link, "wait", autospec=True, side_effect=lambda s, p, t, w=voice.Link.wait: w(s, p, .05)):
            self.assertEqual(voice.Link(board).hear(0), (0, bytes(8000)))
            board.lose = 3
            self.assertRaises(TimeoutError, voice.Link(board).hear, 0)

    def test_other_talk_is_ignored(self):
        v, sent = self.hear([bytes(8000)] * 2, dict(speech=True, tail=.9), dict(text="Mai họp nhóm nhé"))
        self.assertTrue("CALL" not in sent and v.ear.buf == bytes(8000))
        v, sent = self.hear([bytes(32000)] * 12, *[dict(speech=True, tail=.1)] * 10, dict(speech=True, tail=.9), polls=22)
        self.assertNotIn("text", [c["op"] for c, _ in v.worker.cmds])  # nói liền quá 9 giây: không nhận chữ
        self.assertLess(max(n for _, n in v.worker.cmds), 9 * 32000 + 32001)
        v, sent = self.hear([bytes(8000), None], dict(speech=True, tail=.1))
        self.assertEqual(v.ear.buf, b"")  # board tắt nghe: bỏ tiếng đang giữ



class DoneInTheSetLanguage(unittest.TestCase):
    def test_vietnamese(self):
        b, (plain, wry, long, late, many) = voice.butler, voice.butler.DONE_VI
        self.assertEqual([b.finished(*x, en=False) for x in (([9, 9], 10), ([1500], 10), ([9], 23))], [many, long, late])
        self.assertEqual({b.finished([9], 10, en=False) for _ in range(500)}, {*plain, *wry})
        for line in (*plain, *wry, long, late, many):
            self.assertEqual(voice.speech.language(line), "vi", line)  # đọc đúng giọng Việt

    def test_follows_the_board(self):
        for en, lang in ((True, "en"), (False, "vi")):
            v = voice.Voice()
            v.events, v.done = {b"NOTICE"}, [(time.time(), 60)]
            with mock.patch.object(mavis.english, "on", en), mock.patch.object(v, "speak", return_value=True) as speak:
                v.announce(None, None)
            self.assertEqual(voice.speech.language(speak.call_args[0][2]), lang)


class Hello(unittest.TestCase):
    def test_hello(self):
        for hour, part in ((5, "morning"), (12, "afternoon"), (18, "evening"), (2, "evening")):
            self.assertTrue(voice.butler.hello(hour).startswith(f"Good {part}, sir."))
        self.assertIn("Welcome back", voice.butler.hello(9, True))
        v, board = voice.Voice(), mock.Mock()
        with mock.patch.object(v, "call", side_effect=[False, TimeoutError, True]), mock.patch.object(v, "speak") as speak:
            self.assertFalse(v.hello(board, None, False))
            self.assertFalse(v.hello(board, None, False))
            speak.assert_not_called()
            self.assertTrue(v.hello(board, None, False))
        self.assertEqual(speak.call_args[0][3], voice.speech.LINES)
        self.assertIn(b"at your service", board.write.call_args[0][0])


if __name__ == "__main__":
    unittest.main()
