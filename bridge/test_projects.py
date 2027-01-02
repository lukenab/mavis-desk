import sandbox  # noqa: F401  phải đứng trước voice
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import apps
import climate
import knobs
import music
import power
import projects
import tank
import voice

NAMES = ("Nexus", "Nexus-e2e", "Nexus-mavis", "mavis-desk", "fish-feeding", "github-workflow", "Semester_6", "Semester_7", "algorithm-practice", ".git")


class Projects(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "Work"
        for n in NAMES:
            (self.root / n).mkdir(parents=True)
        projects.FILE.write_text(json.dumps([str(self.root)]), encoding="utf-8")
        self.addCleanup(lambda: projects.FILE.unlink(missing_ok=True))
        opened = mock.patch.object(projects, "open_in_code", return_value=True)
        self.opened = opened.start()
        self.addCleanup(opened.stop)
        self.v = voice.Voice()
        self.v.brain = mock.Mock(ask=mock.Mock(return_value="Indeed, sir."))

    def say(self, *ways):
        with mock.patch.object(self.v, "match_command", return_value=""), mock.patch.object(voice.brain, "allowed", return_value=True):
            return self.v.consider(lambda: None, ways[0], lambda: ([], None), ways[1:])

    def names(self):
        return [c.args[0].name for c in self.opened.call_args_list]

    def test_understands(self):
        for s, want in {"Mở dự án Nexus": ("nexus", True), "Mavis, mở dự án Nexus bằng VS Code đi": ("nexus", True), "Open project Nexus in VS Code": ("nexus", True),
                        "open the mavis desk folder in VS Code please": ("mavis desk", True), "mở fish feeding trong vi ét cốt": ("fish feeding", True),
                        "Mở dự án": ("", True), "Mở dự án Nexus mavis": ("nexus mavis", True), "mở dự án mavis desk giúp tôi": ("mavis desk", True), "mở thư mục fish feeding": ("fish feeding", True), "Mở Nexus": ("nexus", False)}.items():
            self.assertEqual(projects.understand(s, voice.fold), want, s)
        for s in ("Dự án Nexus là gì", "Đừng mở dự án Nexus", "Đóng dự án Nexus", "mở thư mục", ""):
            self.assertIsNone(projects.understand(s, voice.fold), s)
        for s in ("Mở dự án Nexus", "Open project Nexus in VS Code", "mở Nexus bằng VS Code"):
            self.assertFalse(any(m.understand(s, voice.fold) for m in (apps, power, tank, knobs, climate, music)), s)

    def test_match(self):
        def match(name):
            return [p.name for p in projects.match(name, projects.folders(), voice.fold, voice.sound)]
        for said, want in {"Nexus": ["Nexus"], "nê sớt": ["Nexus"], "mavis desk": ["mavis-desk"], "nexus mavis": ["Nexus-mavis"], "fish feeding": ["fish-feeding"], "học kỳ bảy": ["Semester_7"], "semester 6": ["Semester_6"],
                           "algorithm": ["algorithm-practice"], "semester 9": [], "Photoshop": [], "cửa sổ": [], "": []}.items():
            self.assertEqual(match(said), want, said)
        self.assertEqual(set(match("semester")), {"Semester_6", "Semester_7"})

    def test_opens_only_after_a_yes(self):
        ok, shown, spoken = self.say("Mở dự án Nexus")
        self.assertEqual((ok, spoken), (True, "Open Nexus in VS Code, sir?"))
        self.assertIn("Work\\Nexus", shown)
        self.opened.assert_not_called()
        self.assertEqual(self.say("Có")[1], "Opening Nexus, sir.")
        self.assertEqual(self.names(), ["Nexus"])
        self.say("Có")  # một lần đồng ý chỉ mở một lần
        self.assertEqual(self.names(), ["Nexus"])

    def test_anything_else_opens_nothing(self):
        for reply in ("Không", "No", "Thôi", "What is a mutex?", "Mở Zalo", "Yesterday", "Không có"):
            self.say("Open project Nexus")
            with mock.patch.object(apps, "start", return_value="new"):
                self.say(reply)
            self.say("Có")
            self.opened.assert_not_called()
        self.say("Mở dự án Nexus")
        self.say("Có", "Không")  # hai cách nghe trái nhau
        self.opened.assert_not_called()
        self.say("Mở dự án Nexus")
        self.v.asking_project = (*self.v.asking_project[:2], time.time() - 1)
        self.say("Có")
        self.opened.assert_not_called()

    def test_asks_which_then_confirms(self):
        said = self.say("Mở dự án semester")[2]
        self.assertTrue(said.endswith("?") and "Semester_6" in said and "Semester_7" in said, said)
        self.say("Có")  # chưa chọn cái nào
        self.opened.assert_not_called()
        self.say("Mở dự án semester")
        self.assertEqual(self.say("semester 7")[2], "Open Semester 7 in VS Code, sir?")
        self.opened.assert_not_called()
        self.say("Yes")
        self.assertEqual(self.names(), ["Semester_7"])

    def test_correcting_the_name(self):
        self.say("Mở dự án Nexus")
        self.assertEqual(self.say("Không, mavis desk")[2], "Open mavis desk in VS Code, sir?")
        self.say("Ừ")
        self.assertEqual(self.names(), ["mavis-desk"])

    def test_no_name_or_unknown(self):
        self.assertEqual(self.say("Mở dự án")[2], "Which project, sir?")
        self.assertEqual(self.say("fish feeding")[2], "Open fish feeding in VS Code, sir?")
        self.assertEqual(self.say("Mở dự án Photoshop")[:2], (False, "I found no such project, sir."))
        self.assertEqual(self.say("Mở Photoshop")[1], "Indeed, sir.")  # không nói là dự án thì để Haiku trả lời
        projects.FILE.unlink()
        self.assertFalse(self.say("Mở dự án Nexus")[0])
        self.opened.assert_not_called()

    def test_project_question_replaces_sleep_question(self):
        self.say("cho máy ngủ")
        self.say("Mở dự án Nexus")
        self.assertEqual(self.v.asking_sleep, 0)

    def test_haiku_still_has_to_ask(self):
        self.v.brain.ask.return_value = "PROJECT Nexus"
        self.assertEqual(self.say("Mỡ rự án nét xù")[2], "Open Nexus in VS Code, sir?")
        self.opened.assert_not_called()


if __name__ == "__main__":
    unittest.main()
