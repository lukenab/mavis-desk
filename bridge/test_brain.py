import sandbox  # noqa: F401 (phải đứng đầu)
import sys
import time
import unittest
from unittest import mock

import brain

# claude giả: trả lời theo chữ cuối của câu hỏi
FAKE = """
import json, sys, time
n = 0
for line in sys.stdin:
    q = json.loads(line)["message"]["content"]; n += 1
    if q.endswith("(follow-up)"): print(json.dumps({"type": "result", "result": "NONE."}), flush=True); continue
    print("rác"); print(json.dumps({"type": "assistant"}))
    if q.endswith("slow"): time.sleep(30)
    if q.endswith("die"): break
    print(json.dumps({"type": "result", "is_error": q.endswith("bad"), "result": f"**{n}** {q}"}), flush=True)
"""


class BrainTest(unittest.TestCase):
    def setUp(self):
        real = brain.subprocess.Popen
        self.calls = []

        def popen(cmd, **kw):
            self.calls.append((cmd, kw))
            return real([sys.executable, "-X", "utf8", "-c", FAKE], **kw)
        for p in (mock.patch.object(brain.shutil, "which", return_value="claude"),
                  mock.patch.object(brain.subprocess, "Popen", popen),
                  mock.patch.dict(brain.os.environ, ANTHROPIC_API_KEY="x", CLAUDECODE="1")):
            p.start()
            self.addCleanup(p.stop)
        self.b = brain.Brain()
        self.addCleanup(self.b.stop)

    def ask(self, q, cancelled=lambda: False):
        return self.b.ask(q, cancelled)

    def test_answers_and_starts_over(self):
        self.assertRegex(self.ask("hi"), r"^1 \[\w+day, \w+ \d+, \d{4}, \d\d:\d\d\] hi$")
        self.assertRegex(self.ask("again"), "^2 ")
        self.assertEqual(self.b.ask("họp chưa", lambda: False, named=False), "")
        cmd, kw = self.calls[0]
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertFalse({"ANTHROPIC_API_KEY", "CLAUDECODE"} & set(kw["env"]))
        for _ in range(brain.MAX_TURNS - 3):
            self.ask("x")
        self.assertRegex(self.ask("fresh"), "^1 ")
        self.assertEqual(len(self.calls), 2)

    def test_thoughts_are_never_read_aloud(self):
        leak = "Vietnamese question, so reply in Vietnamese."
        for said in (leak, "Vietnamese request, so reply in Vietnamese as Mavis. One short sentence, under 10 words."):
            self.assertTrue(brain.aside(said), said)
        for said in ("Cậu cứ kể, tôi đang nghe đây.", "Vietnamese is a tonal language, sir.", "He did not reply, sir.", "NONE", "PLAY Lạc Trôi"):
            self.assertFalse(brain.aside(said), said)
        with mock.patch.object(self.b, "ask_once", side_effect=[leak, "Chào cậu."]):
            self.assertEqual(self.ask("chào"), "Chào cậu.")
        with mock.patch.object(self.b, "ask_once", side_effect=[leak, leak]):
            self.assertRaises(RuntimeError, self.ask, "chào")

    def test_trouble_never_leaks_into_next_answer(self):
        self.assertRaises(RuntimeError, self.ask, "bad")
        self.assertRaises(RuntimeError, self.ask, "die")
        with mock.patch.object(brain, "WAIT", 0.3):
            self.assertRaises(TimeoutError, self.ask, "slow")
        self.assertIsNone(self.ask("slow", lambda: True))
        self.assertRegex(self.ask("ok"), "^1 .*ok$")
        self.b.used = time.time() - brain.IDLE_LIMIT - 1
        self.b.reap()
        self.assertIsNone(self.b.proc)

    def test_limit_and_length(self):
        def u(five, week, reset=9e9):
            return mock.Mock(value={"five": (five, reset), "week": (week, 9e9)})
        self.assertTrue(brain.allowed(u(90, 95)) and brain.allowed(mock.Mock(value=None)) and brain.allowed(u(99, 5, 1)))
        self.assertFalse(brain.allowed(u(91, 5)) or brain.allowed(u(5, 96)))
        self.assertEqual(brain.tidy("Yes, *sir*.\n"), "Yes, sir.")
        self.assertEqual(brain.tidy("CALC 50*1.06**5"), "CALC 50*1.06**5")
        self.assertEqual(brain.tidy("A first sentence that is long enough, sir. " + "word " * 30), "A first sentence that is long enough, sir.")
        self.assertLessEqual(len(brain.tidy("word " * 60)), brain.LONGEST)


if __name__ == "__main__":
    unittest.main()
