import sandbox  # noqa: F401 (phải đứng đầu)
import re
import time
import unittest
from pathlib import Path
from unittest import mock

import english
import mavis

HERE = Path(__file__).parent


@mock.patch.object(english, "on", True)
class English(unittest.TestCase):
    def plain(self, text):
        self.assertTrue(text.replace("…", "").isascii(), text)

    def test_every_activity(self):
        for name, inp in (("Edit", dict(file_path="a/b.py")), ("Write", dict(file_path="b.py")), ("Read", dict(file_path="b.py")),
                          ("Bash", dict(command="ls")), ("Grep", dict(pattern="x")), ("WebSearch", dict(query="q")),
                          ("Task", dict(description="d")), ("Skill", dict(skill="s")), ("AskUserQuestion", {}),
                          ("ExitPlanMode", {}), ("mcp__a__b_c", {}), ("TodoWrite", {})):
            vi = mavis.describe(name, inp)
            for text in (vi, "Chờ cậu cho phép: " + vi):
                self.assertNotEqual(english.activity(text), text)
                self.plain(english.activity(text))
        self.assertEqual(english.activity("Chờ cậu cho phép: Chạy lệnh: Đẩy code"), "Needs approval: Run: Đẩy code")
        source = (HERE / "mavis.py").read_text(encoding="utf-8")
        fixed = re.findall(r'"((?:Đang|Chờ|Đã xong)[^":%]*)"', source)
        self.assertGreater(len(fixed), 6)
        for text in fixed:
            self.plain(english.activity(text))

    def test_every_notice(self):
        n, now = mavis.Notifier(), time.time()
        reset = {"five": int(now + 3 * 3600), "week": int(now + 5 * 86400)}
        made = []
        for five, week in ((10, 10), (60, 60), (82, 82), (96, 96), (3, 3)):
            made += n.usage({"five": (five, reset["five"]), "week": (week, reset["week"])}, now)
        self.assertGreaterEqual(len(made), 8)
        for kind, title, text in made:
            t, x = english.notice(title, text)
            self.plain(t + x)
            self.assertLessEqual(len(t), 30)
            self.assertLessEqual(len(x), 110)
        self.assertEqual(english.notice("Claude cần cậu", "Sửa: lỗi A: Chờ cậu cho phép: Sửa x.py"),
                         ("Claude needs you", "Sửa: lỗi A: Needs approval: Edit x.py"))
        self.assertEqual(english.notice("Xong việc rồi", "Sửa lỗi"), ("Job done", "Sửa lỗi"))
        self.assertEqual((english.moment("T5 12g"), english.moment("14:17"), english.span("1g30")), ("Thu 12h", "14:17", "1h30"))

    def test_names_stay_and_vietnamese_is_default(self):
        s = dict(id="a", state=1, elapsed=9, step=1, total=2, since=0, model="", name="Sửa lỗi", project="p", activity="Sửa x.py",
                 agents=[dict(name="Tìm lỗi", activity="Đọc y.py", elapsed=5)])
        none = type("U", (), {"value": None, "fetched": 0})
        text = mavis.frame([s], none)
        self.assertTrue("Sửa lỗi" in text and "Edit x.py" in text and "Tìm lỗi\tRead y.py" in text, text)
        with mock.patch.object(english, "on", False):
            self.assertIn("Sửa x.py", mavis.frame([s], none))


if __name__ == "__main__":
    unittest.main()
