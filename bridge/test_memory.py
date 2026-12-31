import sandbox  # noqa: F401 (phải đứng đầu)
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import memory
from voice import fold


class MemoryTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        p = mock.patch.object(memory, "FILE", Path(d.name) / "v/memory.json")
        p.start()
        self.addCleanup(p.stop)
        self.m = memory.Memory(fold)

    def notes(self):
        return [n["text"] for n in memory.Memory(fold).data["notes"]]  # đọc lại từ đĩa

    def test_notes(self):
        for said, kept in (("remember that my exam is on Friday", "my exam is on Friday"), ("Remember my locker code is 41", "my locker code is 41"),
                           ("please remember to call Nam", "to call Nam"), ("Nhớ giúp tôi là thứ Sáu tôi thi", "thứ Sáu tôi thi"),
                           ("Hãy ghi nhớ rằng tôi dị ứng tôm", "tôi dị ứng tôm"), ("Don't forget that rent is due on the fifth", "rent is due on the fifth")):
            self.assertEqual(self.m.command(said), "Noted, sir.", said)
            self.assertEqual(self.notes()[-1], kept)
        for said in ("do you remember my exam", "remember what I asked yesterday", "Remember me?", "note the time", "Nhớ gì về tôi không",
                     "Bạn có nhớ hôm qua tôi hỏi gì không", "What is the capital of France", "forget it", "nhớ nhà quá"):
            self.assertIsNone(self.m.command(said), said)
        self.assertIsNone(self.m.command("remember to buy milk", named=False))  # có thể đang dặn người khác
        self.assertEqual(self.m.command("forget about my locker code"), "Forgotten, sir.")
        self.assertEqual(self.m.command("Quên chuyện dị ứng tôm đi"), "Forgotten, sir.")
        self.assertEqual(self.m.command("forget about the spaceship"), "I have no such note, sir.")
        self.assertEqual(self.m.command("forget that"), "Forgotten, sir.")
        self.assertEqual(self.notes(), ["my exam is on Friday", "to call Nam", "thứ Sáu tôi thi"])

    def test_forget_everything_needs_two_times(self):
        self.m.command("remember that a is b")
        self.m.add("q", "a")
        for said in ("forget everything", "Xóa hết trí nhớ đi"):
            self.assertIn("again to confirm", self.m.command(said))
            self.assertEqual(len(self.notes()), 1)
            self.m.asked_all = 0
        self.m.command("forget everything")
        self.assertEqual(self.m.command("Forget everything."), "All forgotten, sir.")
        self.assertEqual(memory.Memory(fold).data, dict(talk=[], notes=[]))

    def test_context_only_when_needed(self):
        day = 86400
        noon = time.time() - 60
        self.m.data["talk"] = [dict(at=noon - 8 * day, q="old", a="x"), dict(at=noon - 2 * day, q="Capital of Peru?", a="Lima, sir."),
                               dict(at=noon - day, q="Thủ đô của Úc là gì", a="Canberra, sir."), dict(at=noon, q="17 times 23", a="391, sir.")]
        self.m.command("remember that my exam is on Friday")
        for q in ("What is the capital of France?", "Cho tôi biết thủ đô nước Pháp", "Tell me a joke", "Kể tôi nghe chuyện cười"):
            self.assertEqual(self.m.context(q), "", q)
        self.assertRegex(self.m.context("When is my exam?"), r"^- noted .*: my exam is on Friday$")
        for q in ("What did I ask you yesterday?", "Hôm qua tôi hỏi gì?"):
            self.assertTrue(self.m.recalls(q))
            c = self.m.context(q)
            self.assertTrue("Canberra" in c and "Lima" not in c and "391" not in c, c)
        self.assertIn("Lima", self.m.context("Did I ask about Peru?"))
        self.assertNotIn("old", self.m.context("Do you remember anything?"))
        for q in ("Nexus đang làm gì", "Tôi muốn hỏi hạn mức còn bao nhiêu", "How much of my limit is left?"):
            self.assertFalse(self.m.recalls(q), q)
        self.m.cleaned = 0
        self.m.tidy()
        self.assertEqual(len(memory.Memory(fold).data["talk"]), 3)

    def test_nothing_on_record_and_broken_file(self):
        self.assertIn("nothing on record", self.m.context("What did I ask yesterday?"))
        self.m.add("q", "a")
        memory.FILE.write_text("{hỏng", encoding="utf-8")
        self.assertEqual(memory.Memory(fold).data["talk"], [])
        self.assertTrue(memory.FILE.with_suffix(".bad").exists())


if __name__ == "__main__":
    unittest.main()
