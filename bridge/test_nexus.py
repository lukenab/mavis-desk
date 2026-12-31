"""python -m unittest discover -s bridge"""
import sandbox  # noqa: F401 (phải đứng đầu)
import json
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock

import mavis
import nexus
import voice

NOW = datetime(2026, 12, 31, 13, 0)  # thứ Năm


def task(title, date="2026-12-31", at="", remind=None):
    return dict(id=title, title=title, date=date, time=at, remind=remind)


TASKS = [task("Cũ", "2026-12-29"), task("Dọn bàn"), task("Họp nhóm EXE201", at="14:00"), task("Team call", at="16:30"),
         task("Nộp báo cáo", "2027-01-01", "09:00"), task("Ôn IELTS", "2027-01-03")]


class Store(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name in ("FILE", "KEY_FILE"):
            p = mock.patch.object(nexus, name, Path(folder.name) / name)
            p.start()
            self.addCleanup(p.stop)
        nexus.KEY_FILE.write_text("x")

    def make(self, *tasks, **settings):
        n = nexus.Nexus()
        n.tasks, n.settings = list(tasks), {**nexus.DEFAULTS, **settings}
        return n


class Reminders(Store):
    def titles(self, n, now):
        return [t["title"] for t in n.due(now)]

    def test_once_at_the_right_minute(self):
        n = self.make(task("A", at="14:00"), task("B", at="14:00", remind=30), task("C", at="14:00", remind=-1), task("D"))
        self.assertEqual(self.titles(n, NOW.replace(minute=29)), [])
        self.assertEqual(self.titles(n, NOW.replace(minute=30)), ["B"])
        self.assertEqual([t["title"] for t in n.due(NOW.replace(minute=45), mark=False)], ["A"])
        self.assertEqual(self.titles(n, NOW.replace(minute=45)), ["A"])
        self.assertEqual(self.titles(n, NOW.replace(minute=46)), [])
        again = nexus.Nexus()  # khởi động lại máy không nhắc lại
        again.tasks = n.tasks
        self.assertEqual(self.titles(again, NOW.replace(minute=47)), [])

    def test_changed_time_reminds_again_and_long_gone_does_not(self):
        n = self.make(task("A", at="14:00"))
        n.due(NOW.replace(minute=50))
        n.tasks = [task("A", at="15:00")]
        self.assertEqual(self.titles(n, NOW.replace(hour=14, minute=45)), ["A"])
        self.assertEqual(self.titles(self.make(task("B", at="12:00")), NOW), [])
        self.assertEqual(self.titles(self.make(task("C", remind=0)), NOW), ["C"])  # cả ngày, nhắc 7:00, máy mở trễ

    def test_snooze(self):
        n = self.make(task("A", at="13:15"))
        self.assertEqual(self.titles(n, NOW), ["A"])
        n.snooze(NOW)
        self.assertEqual(self.titles(n, NOW + timedelta(minutes=9)), [])
        self.assertEqual(self.titles(n, NOW + timedelta(minutes=10)), ["A"])
        self.assertEqual(self.titles(n, NOW + timedelta(minutes=11)), [])
        n.snooze(NOW)
        n.tasks = []  # làm xong rồi
        self.assertEqual(self.titles(n, NOW + timedelta(minutes=30)), [])

    def test_snooze_three_times_at_most(self):
        n, now = self.make(task("A", at="13:15")), NOW
        for left in (True, True, True, False):
            self.assertEqual(self.titles(n, now), ["A"])
            self.assertEqual(n.can_snooze, left)
            n.snooze(now)
            now += timedelta(minutes=10)
        self.assertEqual(self.titles(n, now), [])

    def test_off(self):
        self.assertEqual(self.titles(self.make(task("A", at="13:05"), remindOn=False), NOW), [])
        n = self.make(task("A", at="13:05"))
        nexus.KEY_FILE.unlink()
        self.assertEqual(self.titles(n, NOW), [])

    def test_quiet_hours(self):
        s = nexus.DEFAULTS
        self.assertEqual([nexus.quiet(NOW.replace(hour=h), s) for h in (21, 22, 3, 7)], [False, True, True, False])
        self.assertFalse(nexus.quiet(NOW.replace(hour=23), {**s, "quietOn": False}))
        self.assertTrue(nexus.quiet(NOW, {**s, "quietFrom": "12:00", "quietTo": "14:00"}))

    def test_words(self):
        say = lambda *t, now=NOW: nexus.spoken_reminder(t, now)
        self.assertEqual(say(task("Họp", at="13:15")), "You have a task in 15 minutes, sir.")
        self.assertEqual(say(task("Team call", at="14:00")), "Team call in 1 hour, sir.")
        self.assertEqual(say(task("Họp", at="13:00")), "It is time for your task, sir.")
        self.assertEqual(say(task("Họp", "2027-01-01")), "You have a task due tomorrow, sir.")
        self.assertEqual(say(*TASKS[:2]), "Two tasks are coming up, sir.")


class Questions(unittest.TestCase):
    def ask(self, text, tasks=TASKS):
        return nexus.ask(voice.fold(text), tasks, NOW)

    def test_answers(self):
        for q in ("What do I have today?", "What's on today?", "Hôm nay tôi có việc gì?", "Lịch hôm nay"):
            self.assertEqual(self.ask(q), ("Three today, sir. First, Họp nhóm EXE201 at 14:00.", "Three today, sir. First, one at 2 PM."), q)
        for q in ("What's due tomorrow?", "Anything tomorrow?", "Ngày mai có gì không?"):
            self.assertEqual(self.ask(q)[0], "One tomorrow, sir: Nộp báo cáo at 09:00.", q)
        for q in ("What's next?", "What is my next task?", "Việc tiếp theo là gì?"):
            self.assertEqual(self.ask(q), ("Họp nhóm EXE201 at 14:00, sir.", "A task at 2 PM, sir."), q)
        self.assertEqual(self.ask("Is anything overdue?")[0], "One overdue, sir: Cũ on December 29.")
        self.assertEqual(self.ask("What do I have this week?")[0], "Five this week, sir. First, Họp nhóm EXE201 at 14:00.")
        self.assertEqual(self.ask("What do I have today?", [])[0], "Nothing today, sir.")

    def test_many_ways_to_ask(self):
        for q in ("what next", "What should I do today?", "Do I have any work today?", "Tell me about my schedule for today", "What's my to-do list?",
                  "What's in my Nexus today?", "Remind me what I have today", "Hôm nay tôi phải làm gì", "Chiều nay tôi có việc gì không"):
            self.assertIsNotNone(self.ask(q), q)
        for q in ("What should I do next?", "When is my next task?", "What time is my next task?", "What is the next task on Nexus?", "What's the next?"):
            self.assertEqual(self.ask(q)[1], "A task at 2 PM, sir.", q)

    def test_leaves_the_rest(self):
        for q in ("What's today?", "What day is tomorrow?", "What time is it?", "How much of my limit is left?", "What is Nexus doing?", "Có gì cần tôi không?",
                  "Does anything need me?", "When is my EXE meeting?", "What is the capital of Australia?", "Còn bao nhiêu hạn mức", "Hôm nay ngày mấy"):
            self.assertIsNone(self.ask(q), q)
        self.assertTrue(nexus.about(voice.fold("When is my EXE meeting?")))
        self.assertFalse(nexus.about(voice.fold("What is the capital of Australia?")))

    def test_vietnamese_titles_are_not_spoken_and_answers_fit(self):
        for q in ("today", "tomorrow", "next", "overdue", "this week"):
            shown, said = self.ask("what tasks do I have " + q, [task("Ừ rất dài " * 10, t["date"], t["time"]) for t in TASKS])
            self.assertTrue(said.isascii(), said)
            self.assertLessEqual(len(shown), 108)

    def test_records(self):
        r = nexus.records(TASKS, NOW)
        self.assertIn("- Thu 2026-12-31 14:00: Họp nhóm EXE201", r)
        self.assertEqual(nexus.records([], NOW), "- nothing scheduled")


class Screen(Store):
    def test_lines(self):
        self.assertEqual(nexus.lines(TASKS, NOW, False), (3, [("Nay", "Dọn bàn"), ("14:00", "Họp nhóm EXE201"), ("16:30", "Team call")]))
        late = NOW.replace(hour=23)
        self.assertEqual(nexus.lines(TASKS[2:], late, False), (0, [("Mai", "Nộp báo cáo"), ("CN", "Ôn IELTS")]))
        self.assertEqual(nexus.lines(TASKS[2:], late, True)[1][1][0], "Sun")

    def test_packet(self):
        n = self.make(task("Họp\tnhóm", (datetime.now() + timedelta(days=1)).date().isoformat()))
        self.assertEqual(mavis.plan(n), "P\t0\tMai\tHọp nhóm\n")
        nexus.KEY_FILE.unlink()
        self.assertEqual(mavis.plan(n), "P\t-1\n")


class Server(Store):
    def serve(self, code, body=b"", **headers):
        seen = self.seen = []

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                seen.append((self.path, self.headers["Authorization"]))
                self.send_response(code)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a): pass
        s = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=s.serve_forever, daemon=True).start()
        self.addCleanup(s.server_close)
        self.addCleanup(s.shutdown)
        return f"http://127.0.0.1:{s.server_port}"

    def read(self, n):
        n.refresh()
        while n.busy:
            time.sleep(0.01)
        with mock.patch.object(nexus, "idle_seconds", lambda: 9999):
            n.poll()

    def test_reads_and_keeps(self):
        body = dict(tasks=[dict(id="1", title="A", date="2026-12-31", time="", remind=None, prio="mid")], tz="Asia/Ho_Chi_Minh", settings=dict(remindBefore=5))
        url = self.serve(200, json.dumps(body).encode())
        with mock.patch.object(nexus, "URL", url), mock.patch.object(nexus.speech, "load_key", lambda f: "nxm_k"):
            n = nexus.Nexus()
            self.read(n)
        self.assertEqual(self.seen, [("/api/device/tasks", "Bearer nxm_k")])
        self.assertEqual((n.tasks[0]["title"], n.settings["remindBefore"], n.settings["remindAt"]), ("A", 5, "07:00"))
        self.assertEqual(nexus.Nexus().tasks, n.tasks)  # mất mạng vẫn còn lịch

    def test_refused_key_forgets_and_lost_network_keeps(self):
        with mock.patch.object(nexus.speech, "load_key", lambda f: "nxm_k"):
            n = self.make(task("A"))
            with mock.patch.object(nexus, "URL", self.serve(500)):
                self.read(n)
            self.assertTrue(n.tasks and n.connected and n.error and not n.busy)
            self.assertAlmostEqual(n.next - time.time(), nexus.RETRY, delta=10)
            with mock.patch.object(nexus, "URL", self.serve(401)):
                self.read(n)
            self.assertFalse(n.tasks or n.connected)
            t = time.time() + 5
            os.utime(nexus.KEY_FILE, (t, t))  # cậu dán khóa mới
            self.assertTrue(n.connected)

    def test_key_never_follows_a_redirect(self):
        other = self.serve(200, b"{}")
        elsewhere = self.seen
        with self.assertRaises(RuntimeError):
            nexus.fetch("nxm_k", self.serve(302, Location=other + "/x"))
        self.assertEqual(elsewhere, [])


if __name__ == "__main__":
    unittest.main()
