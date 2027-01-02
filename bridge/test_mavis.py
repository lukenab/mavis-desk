"""python -m unittest discover -s bridge"""
import sandbox  # noqa: F401 (phải đứng đầu)
import json
import os
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import mavis as cd

NOW = datetime(2026, 12, 29, 10, 54)


class Usage(unittest.TestCase):
    def test_real_output(self):
        text = ("You are currently using your subscription\n\n"
                "Current session: 19% used · resets Dec 29, 3:30pm (Asia/Ho_Chi_Minh)\n"
                "Current week (all models): 33% used · resets Dec 29, 11am (Asia/Ho_Chi_Minh)\n"
                "Current week (Opus): 90% used · resets Dec 30, 11am\n  100% of your usage came from x")
        u = cd.parse_usage(text, NOW)
        self.assertEqual(u["five"], (19, int(datetime(2026, 12, 29, 15, 30).timestamp())))
        self.assertEqual(u["week"], (33, int(datetime(2026, 12, 29, 11, 0).timestamp())))

    def test_reset_forms(self):
        f = lambda s: cd.parse_reset(s, NOW)
        self.assertEqual(f("resets 12am"), int(datetime(2026, 12, 30, 0, 0).timestamp()))
        self.assertEqual(f("resets Jan 2, 9:05am"), int(datetime(2027, 1, 2, 9, 5).timestamp()))
        self.assertEqual(f("resets Jan 5, 2027, 11am (Asia/Ho_Chi_Minh)"), int(datetime(2027, 1, 5, 11, 0).timestamp()))
        self.assertEqual(f("resets Jan 5, 2027 at 11:30am"), int(datetime(2027, 1, 5, 11, 30).timestamp()))
        self.assertEqual(f("resets 12:30pm"), int(datetime(2026, 12, 29, 12, 30).timestamp()))
        self.assertEqual(f(""), 0)

    def test_missing(self):
        self.assertEqual(cd.parse_usage("hello")["five"], (-1, 0))


class Forecast(unittest.TestCase):
    H = 3600

    def test_math(self):
        f = lambda pct, elapsed, w=5 * 3600: cd.forecast(pct, 10**9 + w, w, 10**9 + elapsed)
        self.assertEqual(f(50, 2 * self.H), (10**9 + 4 * self.H, 100))   # 25%/giờ -> hết sau 4 giờ
        self.assertEqual(f(20, 2 * self.H), (0, 50))
        self.assertEqual(f(40, 2 * self.H), (0, 100))                    # vừa khít
        self.assertEqual(f(0, 2 * self.H), (0, 0))
        self.assertEqual(f(5, 600), (-1, 0))                             # mới 10 phút
        self.assertEqual(f(50, 5 * self.H), (-1, 0))                     # đã tới giờ làm mới
        self.assertEqual(f(-1, self.H), (-1, 0))
        self.assertEqual(cd.forecast(30, 0, 5 * self.H, 10**9), (-1, 0))
        self.assertEqual(f(100, self.H), (10**9 + self.H, 100))
        self.assertEqual(f(60, 3 * 86400, 7 * 86400), (10**9 + 5 * 86400, 100))

    def test_text(self):
        now = NOW.timestamp()
        self.assertEqual(cd.eta_text(datetime(2026, 12, 29, 14, 17).timestamp(), now), "14:17")
        self.assertEqual(cd.eta_text(datetime(2026, 12, 31, 12, 5).timestamp(), now), "T5 12g")
        self.assertEqual(cd.eta_text(datetime(2027, 1, 3, 8, 0).timestamp(), now), "CN 8g")
        self.assertEqual([cd.span(x) for x in (59, 1500, 5400, 158400)], ["0p", "25p", "1g30", "1n20g"])

    def test_one_notice_per_window(self):
        n, t, w = cd.Notifier(), 10**9, 5 * self.H
        u = lambda pct, reset: {"five": (pct, reset), "week": (-1, 0)}
        self.assertEqual(len(n.usage(u(62, t + w), t + 2 * self.H)), 1)
        self.assertEqual(n.usage(u(66, t + w + 60), t + 2 * self.H + 120), [])
        self.assertEqual(n.usage(u(10, t + 2 * w), t + w + 1200), [])          # chưa tới 20%
        self.assertEqual(len(n.usage(u(62, t + 2 * w), t + w + 2 * self.H)), 1)
        self.assertEqual(n.usage(u(41, t + 3 * w), t + 2 * w + 2 * self.H), [])  # chỉ lệch vài phút


class Jobs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "sessions").mkdir()
        (self.root / "projects/p").mkdir(parents=True)
        self.log = self.root / "projects/p/abcdefgh-1.jsonl"
        self.log.write_text("")

    def session(self, **kw):
        d = dict(pid=os.getpid(), sessionId="abcdefgh-1", kind="interactive", entrypoint="claude-desktop",
                 status="busy", name="Việc A", cwd="D:\\x\\demo", statusUpdatedAt=time.time() * 1000)
        d.update(kw)
        (self.root / "sessions/1.json").write_text(json.dumps(d), encoding="utf-8")

    def add(self, typ, content, **kw):
        with open(self.log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"type": typ, "message": {"content": content, "model": "claude-opus-5-6"}, **kw}) + "\n")

    def tool(self, name, inp, tid="t1", **kw):
        self.add("assistant", [{"type": "tool_use", "id": tid, "name": name, "input": inp}], **kw)

    def test_flow(self):
        self.session()
        s = cd.Sessions(self.root)
        self.tool("mcp__ccd_turn__update_plan", {"items": [{"status": "in_progress"}, {"status": "pending"}]})
        self.tool("Edit", {"file_path": "D:\\x\\main.cpp"})
        self.tool("Read", {"file_path": "phu.txt"}, isSidechain=True)
        r = s.read()[0]
        self.assertEqual((r["activity"], r["step"], r["total"], r["state"], r["model"], r["project"]),
                         ("Sửa main.cpp", 1, 2, cd.BUSY, "Opus 5.6", "demo"))
        self.tool("mcp__ccd_turn__update_plan", {"advance": True})
        self.add("user", "<system-reminder>x</system-reminder>")
        self.assertEqual(s.read()[0]["step"], 2)
        self.tool("AskUserQuestion", {}, "q")
        self.assertEqual(s.read()[0]["state"], cd.WAITING)
        self.add("user", [{"type": "tool_result", "tool_use_id": "q"}])
        self.assertEqual(s.read()[0]["state"], cd.BUSY)
        self.session(status="idle")
        self.assertEqual(s.read()[0]["state"], cd.IDLE)

    def agent(self, name, events, meta=None, age=0):
        d = self.root / "projects/p/abcdefgh-1/subagents"
        d.mkdir(parents=True, exist_ok=True)
        f = d / f"agent-{name}.jsonl"
        f.write_text("".join(json.dumps({"isSidechain": True, **e}) + "\n" for e in events), encoding="utf-8")
        m = d / f"agent-{name}.meta.json"
        m.write_text(json.dumps({"agentType": "Explore", "description": "Việc " + name, **(meta or {})}), encoding="utf-8")
        t = time.time() - age
        os.utime(f, (t, t))
        return f, m

    def test_agents(self):
        read = {"type": "assistant", "message": {"content": [
            {"type": "tool_use", "id": "1", "name": "Read", "input": {"file_path": "a.py"}}]}}
        end = {"type": "user", "toolEndsTurn": True, "message": {"content": [{"type": "tool_result", "tool_use_id": "1"}]}}
        self.session(status="idle")
        s = cd.Sessions(self.root)
        self.assertEqual((s.read()[0]["state"], s.read()[0]["agents"]), (cd.IDLE, []))
        f, m = self.agent("a", [read])
        self.agent("xong", [read, end])
        self.agent("co-finished", [read], {"finished": True})
        self.agent("treo", [read], age=cd.AGENT_SILENT + 60)
        r = s.read()[0]
        self.assertEqual([(a["name"], a["activity"]) for a in r["agents"]], [("Việc a", "Đọc a.py")])
        self.assertEqual((r["state"], r["activity"]), (cd.BUSY, "Chờ trợ lý phụ làm xong"))
        usage = type("U", (), {"value": None, "fetched": 0})
        self.assertRegex(cd.frame([r], usage), r"\t1\nA\t0\t\d+\tViệc a\tĐọc a\.py\nE\n")
        with open(f, "a", encoding="utf-8") as h:
            h.write(json.dumps({"isSidechain": True, **end}) + "\n")
        self.assertEqual((s.read()[0]["state"], s.read()[0]["activity"]), (cd.BUSY, "Đang xem kết quả"))
        with mock.patch.object(cd, "SETTLE", 0):
            self.assertEqual(s.read()[0]["state"], cd.IDLE)
        with open(f, "a", encoding="utf-8") as h:  # được gọi lại
            h.write(json.dumps({"isSidechain": True, **read}) + "\n")
        self.assertEqual(len(s.read()[0]["agents"]), 1)

    def background(self, tid, command, task, age=0, output=None):
        self.tool("Bash", {"command": command, "description": "Mô tả " + tid}, tid)
        self.add("user", [{"type": "tool_result", "tool_use_id": tid}],
                 timestamp=datetime.fromtimestamp(time.time() - age).astimezone().isoformat(),
                 toolUseResult={"backgroundTaskId": task, "backgroundOutputPath": output})

    def test_background_commands(self):
        self.session(status="idle", startedAt=(time.time() - 7200) * 1000)
        s = cd.Sessions(self.root)
        look = lambda: (lambda r: (r["state"], r["activity"]))(s.read()[0])
        idle = (cd.IDLE, "Đã xong, chờ việc mới")
        with mock.patch.object(cd, "SETTLE", 0.001):
            self.background("a", "npm run test:all", "b1")
            self.assertEqual(look(), (cd.BUSY, "Chạy nền: Mô tả a"))
            with open(self.log, "a", encoding="utf-8") as f:
                f.write(json.dumps({"type": "queue-operation", "operation": "enqueue",
                                    "content": "<task-notification>\n<task-id>b1</task-id>"}) + "\n")
            time.sleep(0.01)
            self.assertEqual(look(), idle)
            # bản ghi lặp lại sau khi nén hội thoại không có toolUseResult -> không được tính là chạy lại
            self.add("user", [{"type": "tool_result", "tool_use_id": "a", "content": "running in background with ID: b1"}],
                     toolUseResult=None)
            self.assertEqual(look(), idle)
            self.background("b", "npm run dev", "b2")
            self.background("c", "npm test", "b3", age=3 * 3600)      # thuộc lần mở phiên trước
            self.background("d", "node job.js", "b4", age=1200)       # quá lâu, không có đầu ra
            self.assertEqual(look(), idle)
            self.background("e", "node job.js", "b5", age=1200, output=str(self.log))  # lâu nhưng vẫn đang in
            self.assertEqual(look(), (cd.BUSY, "Chạy nền: Mô tả e"))
            self.tool("TaskStop", {"task_id": "b5"}, "z")
            time.sleep(0.01)
            self.assertEqual(look(), idle)

    def test_counts_cover_hidden_sessions(self):
        job = lambda state, agents=0: dict(id="x", state=state, elapsed=1, step=0, total=0, name="n", project="p",
                                           activity="a", model="m", agents=[dict(name="n", activity="a", elapsed=1)] * agents)
        items = [job(cd.WAITING)] + [job(cd.BUSY, 1)] * 5 + [job(cd.IDLE)] * 2
        usage = type("U", (), {"value": None, "fetched": 0})
        self.assertIn("B\t4\t8\t6\t1\t5\n", cd.frame(items, usage))

    def test_server_pattern(self):
        for c in ("npm run dev", "npx vite", "cd x && next dev -p 3000", "python -m http.server", "tsc --watch", "yarn start"):
            self.assertTrue(cd.SERVER.search(c), c)
        for c in ("npm run build && npm test", "vite build", "npx vitest run", "npm run test:start-up", "pytest -q"):
            self.assertFalse(cd.SERVER.search(c), c)

    def test_skips(self):
        for kw in ({"entrypoint": "sdk-cli"}, {"pid": 99999999}, {"kind": "bg"}, {"cwd": str(cd.WORK)}):
            self.session(**kw)
            self.assertEqual(cd.Sessions(self.root).read(), [])

    def test_long_log_and_partial_line(self):
        self.session()
        with open(self.log, "wb") as f:
            f.write(b"x" * (cd.TAIL_BYTES * 2) + b"\n")
        s = cd.Sessions(self.root)
        s.read()
        self.tool("Read", {"file_path": "a.txt"})
        raw = self.log.read_bytes()
        self.log.write_bytes(raw[:-20])
        s.read()
        with open(self.log, "ab") as f:
            f.write(raw[-20:])
        self.assertEqual(s.read()[0]["activity"], "Đọc a.txt")


class Notes(unittest.TestCase):
    def test_sessions(self):
        n = cd.Notifier()
        s = lambda st: [dict(id="a", state=st, name="A", activity="x")]
        self.assertEqual(n.sessions(s(cd.BUSY), 100), [])
        self.assertEqual(n.sessions(s(cd.WAITING), 105)[0][0], "W")
        self.assertEqual(n.sessions(s(cd.BUSY), 106), [])
        self.assertEqual(n.sessions(s(cd.IDLE), 120)[0][0], "D")
        self.assertEqual(n.done, [(120, 20)])
        n.sessions(s(cd.BUSY), 130)
        self.assertEqual((n.sessions(s(cd.IDLE), 133), n.done), ([], []))

    def test_only_a_finished_job_is_spoken(self):
        self.assertEqual(cd.notice(("D", cd.JOB_DONE, "A"), True), "N\tD\tXong việc rồi\tA\t1\n")
        self.assertEqual(cd.notice(("L", "x", "y")), "N\tL\tx\ty\t0\n")

    def test_usage(self):
        n = cd.Notifier()
        u = lambda p: {"five": (p, 0), "week": (10, 0)}
        self.assertEqual([len(n.usage(u(p))) for p in (50, 81, 85, 96, 97, 3, 4)], [0, 1, 0, 1, 0, 1, 0])


class Wire(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(cd.clean("a\tb\nc 😀 " + "Vie\u0323\u0302t", 50), "a b c Việt")
        self.assertEqual(len(cd.clean("x" * 200, 110)), 110)

    def test_line_fits_firmware_buffer(self):
        s = dict(id="abcdefgh", state=1, elapsed=9, step=1, total=2, since=0, model="Opus 5.6",
                 agents=[dict(name="ệ" * 300, activity="ệ" * 300, elapsed=5)] * 9)
        s.update({k: "ệ" * 300 for k in ("name", "project", "activity")})
        usage = type("U", (), {"value": None, "fetched": 0})
        self.assertLess(max(len(x.encode()) for x in cd.frame([s] * 9, usage).splitlines()), 1024)


class Stop(Exception):
    pass


class FakeBoard:
    in_waiting = 1

    def __init__(self):
        self.sent, self.parts = [], {1: b"REFR", 2: b"ESH\nLANG en\n"}

    def write(self, b):
        self.sent.append(b.decode("utf-8"))

    def read(self, n):
        if len(self.sent) < 3:
            return self.parts.pop(len(self.sent), b"")
        raise Stop


class ArrivalTest(unittest.TestCase):
    def test_greets_once_after_logging_in(self):
        a = cd.Arrival(1000, 1030)
        self.assertTrue(a.look(1031))
        self.assertTrue(a.look(1040))  # màn hình chưa nối thì còn chờ
        self.assertFalse(a.back)
        a.done()
        self.assertFalse(a.look(1041))

    def test_restarting_the_bridge_is_silent(self):
        self.assertFalse(cd.Arrival(1000, 9000).look(9001))

    def test_gives_up_when_the_board_comes_late(self):
        a = cd.Arrival(1000, 1030)
        for now in range(1031, 1700):
            a.look(now)
        self.assertFalse(a.look(1700))

    def test_waking_up_greets_again(self):
        a = cd.Arrival(1000, 9000)
        self.assertFalse(a.look(9060))  # bận nói chuyện một phút không phải là ngủ
        self.assertTrue(a.look(20000))
        self.assertTrue(a.back)


class Loop(unittest.TestCase):
    def test_main_loop(self):
        board, asked = FakeBoard(), []
        usage = {"five": (85, 1), "week": (10, 1)}  # giờ làm mới đã qua -> không dự báo
        with mock.patch.object(cd, "find_board", side_effect=[None, board]), \
                mock.patch.object(cd.time, "sleep"), \
                mock.patch.object(cd.Sessions, "read", return_value=[]), \
                mock.patch.object(cd.UsagePoller, "start", lambda u: setattr(u, "value", usage) or setattr(u, "fetched", 1)), \
                mock.patch.object(cd.UsagePoller, "refresh", lambda u: asked.append(1)), \
                mock.patch.object(cd, "single_instance", return_value=True), \
                mock.patch.object(cd, "logged_in", return_value=0), \
                mock.patch("voice.MODEL", mock.Mock(exists=lambda: False)), \
                mock.patch("sys.argv", ["x"]):
            self.assertRaises(Stop, cd.main)
        self.assertEqual(asked, [1])
        self.assertTrue(cd.english.on)
        cd.english.on = False
        self.assertRegex(board.sent[0], r"\nU\t85\t1\t10\t1\t\d+\t-1\t0\t-1\t0\n")
        self.assertIn("N\tL\tHạn mức 5 giờ: 85%", "".join(board.sent))

    def test_reopens_a_port_that_went_silent(self):
        class Silent(FakeBoard):
            in_waiting, closed = 0, False

            def read(self, n):
                return b""

            def close(self):
                self.closed = True
        board = Silent()
        with mock.patch.object(cd, "find_board", side_effect=[board, Stop]), \
                mock.patch.object(cd, "BOARD_SILENT", 0.5), \
                mock.patch.object(cd.Sessions, "read", return_value=[]), \
                mock.patch.object(cd.UsagePoller, "start"), \
                mock.patch.object(cd, "single_instance", return_value=True), \
                mock.patch.object(cd, "logged_in", return_value=0), \
                mock.patch("voice.MODEL", mock.Mock(exists=lambda: False)), \
                mock.patch("sys.argv", ["x"]):
            self.assertRaises(Stop, cd.main)
        self.assertTrue(board.closed)


if __name__ == "__main__":
    unittest.main()
