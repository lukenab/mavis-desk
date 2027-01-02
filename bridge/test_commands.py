import sandbox  # noqa: F401 (phải đứng đầu)
import unittest
from unittest import mock

import climate
import commands
import knobs
import music
import power
import tank
import voice

OFF, ON, DECOY = "tắt máy lạnh", "bật máy lạnh", ""


class CommandsTest(unittest.TestCase):
    def test_every_command_is_understood(self):
        for meanings in commands.PHRASES.values():
            for meaning in filter(None, meanings):
                if music.understand(meaning, voice.fold) or power.understand(meaning, voice.fold) or tank.understand(meaning, voice.fold):
                    continue
                self.assertTrue(climate.understand(meaning, voice.fold) or knobs.understand(meaning, voice.fold), meaning)
                name = commands.subject(meaning)
                self.assertTrue(climate.unclear(name, voice.fold) or knobs.unclear(name, voice.fold), name)

    def test_choose(self):
        def pick(*scores):
            return commands.choose(scores)
        self.assertEqual(pick((-7.8, -1.3, OFF), (-14.2, -3.6, DECOY), (-15, -2.5, ON)), OFF)
        self.assertEqual(pick((-9.2, -1.5, OFF), (-10.5, -1.8, ON), (-14.3, -3.6, DECOY)), "máy lạnh")  # chưa rõ thì hỏi lại
        self.assertEqual(pick((-7.9, -1.0, DECOY), (-17.8, -3.0, OFF)), "")                            # "đừng tắt máy lạnh"
        self.assertEqual(pick((-6.0, -1.0, OFF), (-7.0, -1.2, DECOY)), "")
        self.assertEqual(pick((-16.0, -2.7, OFF), (-20.0, -4.0, DECOY)), "")

    def test_only_when_words_make_no_sense(self):
        done, asked = [], []
        with mock.patch.object(climate, "connected", lambda: True), mock.patch.object(climate, "obey", lambda *c: done.append(c) or "Done, sir."), \
                mock.patch.object(voice.brain, "allowed", return_value=True):
            v = voice.Voice()
            v.link, v.brain = mock.Mock(), mock.Mock(ask=mock.Mock(return_value="Good evening, sir."))

            def say(heard, match, *also):
                with mock.patch.object(v, "match_command", lambda tick, named: asked.append(named) or match):
                    return v.consider(lambda: None, heard, lambda: ([], None), also)[1]
            self.assertEqual(say("Tak malam", OFF), "Done, sir.")
            self.assertEqual(say("Các, mê lần", "máy lạnh"), "Air conditioner on, off, or a temperature, sir?")
            self.assertEqual(say("tắt", ON), "Done, sir.")  # đang trả lời câu hỏi lại
            self.assertEqual(say("Bật máy lạnh", OFF), "Done, sir.")
            self.assertEqual(done, [("off", None), ("off", None), ("on", None)])
            self.assertEqual(say("mắt mấy lần", "", "Mavis mắt mấy lần"), "Good evening, sir.")
            self.assertEqual(asked, [False, False, True])


if __name__ == "__main__":
    unittest.main()
