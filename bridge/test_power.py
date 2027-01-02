import sandbox  # noqa: F401  phải đứng trước voice
import time
import unittest
from unittest import mock

import climate
import knobs
import music
import power
import voice


class Power(unittest.TestCase):
    def test_understands(self):
        for op, said in dict(off="Tắt màn hình|Mavis, tắt màn hình máy tính đi|Turn off the screen.|turn the monitors off|tắt hết màn hình|Sleep the screen|Slip the screen.|Mavis, sleep|off the screen|of the screen|put the screen to sleep|cho màn hình ngủ",
                             on="Mở màn hình|bật lại màn hình lên|Mavis, turn on the screen please|wake up the screen|On the screen|Own the screen.|wake up|open the screen|on màn hình",
                             sleep="Cho máy ngủ|cho máy tính đi ngủ đi|sleep the computer|Put the computer to sleep|cho máy sleep").items():
            for s in said.split("|"):
                self.assertEqual(power.understand(s, voice.fold), op, s)
                self.assertFalse(knobs.understand(s, voice.fold) or climate.understand(s, voice.fold) or music.understand(s, voice.fold), s)
        for s in ("Tắt máy lạnh", "Tắt máy tính", "giảm độ sáng màn hình", "dim the screen", "mở màn hình lớn hơn", "I did not sleep well",
                  "My sister does not want to sleep", "tui đi ngủ đây", "Đừng tắt màn hình", "What is on the screen?", "only one", "dim the screen a bit", ""):
            self.assertIsNone(power.understand(s, voice.fold), s)

    def test_haiku_may_switch_screens_but_not_sleep(self):
        self.assertEqual([power.order(t) for t in ("SCREEN off", "SCREEN on.", "SCREEN sleep", "Screens off, sir.", "")], ["off", "on", None, None, None])

    def test_agreed(self):
        for s, yes in (("Ừ", 1), ("Có", 1), ("Yes, please.", 1), ("Đồng ý", 1), ("Không", 0), ("No", 0), ("Yesterday", 0), ("Không có", 0), ("", 0)):
            self.assertEqual(power.agreed(s, voice.fold), bool(yes), s)

    def test_sleep_needs_a_yes(self):
        v = voice.Voice()
        self.assertIsNone(v.switch(["Ừ"]))
        self.assertIn("?", v.switch(["cho máy ngủ"])[1])
        self.assertIsNone(v.player.then)
        self.assertIsNone(v.switch(["Không"]))
        self.assertIsNone(v.switch(["Ừ"]))  # đã từ chối thì "ừ" sau đó không tính
        v.switch(["cho máy ngủ"])
        v.asking_sleep = time.time() - 1
        self.assertIsNone(v.switch(["Ừ"]))
        v.switch(["cho máy ngủ"])
        self.assertEqual(v.switch(["Ừ"])[1], "Good night, sir.")
        with mock.patch.object(power, "sleep") as sleep:
            v.player.then([])
        self.assertEqual(sleep.call_count, 1)

    def test_screens(self):
        v = voice.Voice()
        with mock.patch.object(power, "screens_on") as on, mock.patch.object(power, "screens_off") as off, mock.patch.object(music, "control") as control:
            self.assertEqual((v.switch(["mở màn hình"])[1], on.call_count), ("Screens on, sir.", 1))
            v.switch(["tắt màn hình"])
            self.assertEqual(off.call_count, 0)  # đọc xong mới tắt
            v.player.then(["Chrome"])
            self.assertEqual((off.call_count, control.call_args[0]), (1, ("resume", ["Chrome"])))


if __name__ == "__main__":
    unittest.main()
