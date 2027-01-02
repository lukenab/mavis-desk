import sandbox  # noqa: F401  phải đứng trước voice
import unittest
from unittest import mock

import apps
import climate
import knobs
import music
import power
import tank
import voice


class Apps(unittest.TestCase):
    def test_understands(self):
        for app, said in {"VS Code": "Mở VS Code|Mavis, mở Visual Studio Code đi|Open VS Code please|vi ét cốt|mở vi ét cốt|launch the VSCode app",
                          "Word": "Mở Word|Open Word|mở Microsoft Word lên|Mở app Word|mở quốt", "Zalo": "Mở Zalo|bật Zalo lên|Mở gia lô|mở ứng dụng Zalo giúp tôi|Mở giá lô giùm|Open Zalo",
                          "Excel": "Mở Excel|mở ếch xeo", "PowerPoint": "mở PowerPoint|open power point", "Chrome": "Mở Chrome|open Google Chrome", "File Explorer": "mở thư mục|open file explorer",
                          "Docker": "Mở Docker|open Docker Desktop", "Teams": "mở Teams", "Claude": "open Claude", "Notepad": "mở notepad", "Discord": "mở Discord"}.items():
            for s in said.split("|"):
                if s == "vi ét cốt":  # chỉ có tên, không bảo mở
                    self.assertIsNone(apps.understand(s, voice.fold))
                    continue
                self.assertEqual(apps.understand(s, voice.fold), app, s)
                self.assertFalse(any(m.understand(s, voice.fold) for m in (power, tank, knobs, climate, music)), s)

    def test_leaves_the_rest_alone(self):
        for s in ("Đừng mở Zalo", "Đóng Word", "Close Word", "Mở YouTube", "Mở nhạc", "Mở màn hình", "Mở máy lạnh", "Mở hồ cá", "Mở cửa", "Mở Word thế nào",
                  "How do I open Word?", "Word là gì", "Zalo", "Don't open Zalo", "Mở Photoshop", "Bật quạt", "Mở bài Zalo", "Mở", ""):
            self.assertIsNone(apps.understand(s, voice.fold), s)

    def test_haiku_may_only_pick_from_the_list(self):
        self.assertEqual([apps.order(t) for t in ("APP Zalo", "APP vs code.", "APP cmd", "APP", "Apps are fun, sir.")], ["Zalo", "VS Code", None, None, None])

    def test_start(self):
        with mock.patch.object(apps.subprocess, "Popen") as run, mock.patch.object(apps.threading, "Thread"), mock.patch.object(apps.pc, "bring_up", return_value=True) as up, \
                mock.patch.object(apps, "installed", return_value=True) as there, mock.patch.object(apps.pc, "windows", return_value=[(7, "Bài tập - Word")]) as seen:
            self.assertEqual(apps.start("Word"), "front")  # đang mở thì không mở thêm
            up.assert_called_once_with(7)
            run.assert_not_called()
            seen.return_value = [(1, "Program Manager")]
            self.assertEqual(apps.start("File Explorer"), "new")
            run.assert_called_once()
            there.return_value = False
            self.assertIsNone(apps.start("Zalo"))
            run.assert_called_once()

    def test_voice_says_what_happened(self):
        v = voice.Voice()
        for got, ok, said in (("new", True, "Opening Zalo, sir."), ("front", True, "Zalo is in front of you, sir."), (None, False, "Zalo is not installed, sir.")):
            with mock.patch.object(apps, "start", return_value=got):
                self.assertEqual(v.launch("Zalo")[:2], (ok, said))


if __name__ == "__main__":
    unittest.main()
