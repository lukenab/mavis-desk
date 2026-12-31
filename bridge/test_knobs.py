"""python -m unittest discover -s bridge"""
import sandbox  # noqa: F401 (phải đứng đầu)
import unittest
from unittest import mock

import knobs
import voice

V, S = knobs.VOLUME, knobs.SCREEN


class Parse(unittest.TestCase):
    def test_commands(self):
        for want, asked in {
            (V, "up", 20): ("Volume up.", "Turn it up.", "Turn up the volume", "Louder, please.", "Make it louder", "Speak up", "You're too quiet",
                            "Raise the volume", "Tăng âm lượng", "To hơn đi", "Nói to lên", "Nhỏ quá", "Tăng âm lượng lên giúp tui"),
            (V, "down", 20): ("Turn it down", "Volume down", "Lower the volume", "Quieter.", "Too loud", "Giảm âm lượng", "Nhỏ tiếng lại",
                              "Nói nhỏ lại đi", "To quá", "Âm lượng nhỏ hơn", "Cho nhỏ tiếng xuống"),
            (V, "up", 10): ("Turn it up a bit", "A little louder", "Tăng âm lượng một chút", "Increase the volume by 10"),
            (V, "down", 10): ("Turn it down a little", "Nhỏ lại một chút", "Giảm âm lượng bớt 10%"),
            (V, "set", 50): ("Set the volume to 50", "Volume 50%", "Set volume to fifty percent.", "Turn it up to 50", "Âm lượng 50",
                             "Chỉnh âm lượng xuống 50%", "Tăng âm lượng lên 50", "Half volume"),
            (V, "set", 100): ("Maximum volume", "Full volume", "Volume all the way up", "Âm lượng tối đa", "To nhất", "Volume 100"),
            (V, "set", 10): ("Minimum volume", "Âm lượng nhỏ nhất"),
            (V, "aim up", 50): ("Tăng âm lượng 50",),
            (V, "mute", None): ("Mute", "Mavis, mute the sound", "Tắt tiếng", "Tắt loa đi", "Turn off the sound", "Sound off"),
            (V, "unmute", None): ("Unmute", "Un-mute", "Turn the sound back on", "Turn on the sound", "Bật tiếng", "Mở lại tiếng", "Bật loa lên"),
            (V, "ask", None): ("What's the volume?", "Âm lượng bao nhiêu", "What is the current volume?"),
            (S, "up", 20): ("Brighter", "Make the screen brighter", "Turn up the brightness", "Tăng độ sáng", "Sáng hơn", "Màn hình tối quá",
                            "Too dark", "Increase brightness"),
            (S, "down", 20): ("Dim the screen", "Dimmer", "Turn the brightness down", "Giảm độ sáng", "Tối hơn", "Sáng quá", "It's too bright",
                              "Lower the brightness", "Darker"),
            (S, "set", 30): ("Brightness 30", "Set the brightness to 30%", "Độ sáng 30", "Set screen brightness to thirty"),
            (S, "set", 100): ("Maximum brightness", "Sáng nhất", "Độ sáng tối đa", "Full brightness"),
            (S, "set", 5): ("Minimum brightness", "Độ sáng thấp nhất"),
            (S, "ask", None): ("What's the brightness?", "Độ sáng bao nhiêu", "How bright is the screen"),
        }.items():
            for q in asked:
                with self.subTest(q):
                    self.assertEqual(knobs.understand(q, voice.fold)[1:], want, q)

    def test_whose(self):
        for mine, asked in ((False, ("Volume up", "Mavis, volume up", "Can you turn the volume up?", "Tăng âm lượng máy tính", "Louder", "Mute",
                                     "Turn down my computer's volume", "Tăng độ sáng màn hình máy tính của tui", "Giảm âm lượng máy tính",
                                     "Set the laptop brightness to 40", "Âm lượng máy tính bao nhiêu")),
                            (True, ("Lower your volume", "Speak up", "You're too loud", "Nói nhỏ lại", "Giảm âm lượng của Mavis",
                                    "Mavis, dim your screen", "Mute yourself", "Tăng độ sáng của cậu"))):
            for q in asked:
                with self.subTest(q):
                    self.assertEqual(knobs.understand(q, voice.fold)[0], mine)
        self.assertEqual(knobs.understand("Tăng âm lượng máy tính", voice.fold), (False, V, "up", 20))
        self.assertEqual(knobs.understand("Âm lượng máy tính bao nhiêu", voice.fold), (False, V, "ask", None))

    def test_leaves_the_rest_alone(self):
        for q in ("How bright is the sun?", "What is Nexus doing?", "Tắt âm báo tới 7 giờ sáng mai", "What time is it?", "Tắt màn hình", "",
                  "Turn off the screen", "Turn it off", "Còn bao nhiêu hạn mức", "How much of my limit is left?", "Sáng nay tôi có gì",
                  "Who invented the speaker?", "Tôi học tiếng Anh", "Mở nhạc đi", "What do I have today?", "Hôm nay tôi có việc gì", "Tối nay",
                  "Volume and brightness up", "Volume 20 or 30", "Lower", "Tôi đi", "Tối qua", "Nhớ lại đi", "How are you", "Tắt máy tính", "Turn off the computer", "Tắt máy", "Your computer", "The dark side", "Up", "It is a bit much"):
            with self.subTest(q):
                self.assertIsNone(knobs.understand(q, voice.fold), q)


class Fake:
    """Board giả, trả lời SET như firmware."""
    def __init__(self, volume=60, bright=78, loud=60):
        self.v, self.b, self.loud, self.sent = volume, bright, loud, []

    def request(self, data, prefix):
        v, b = map(int, data.split()[1:])
        self.sent.append((v, b))
        if v >= 0:
            self.v = min(v, 100)
        if b >= 0:
            self.b = max(5, min(b, 100))
        self.loud = self.v or self.loud
        return b"SET %d %d %d" % (self.v, self.b, self.loud)


class Loudspeaker:
    level, muted = 60, False

    def __enter__(self): return self
    def __exit__(self, *_): pass
    def get(self): return self.level, self.muted

    def show(self, n):
        type(self).muted = not n
        type(self).level = n or self.level


class Adjust(unittest.TestCase):
    def say(self, board, q):
        v = voice.Voice()
        v.link = board
        return v.consider(lambda: None, q, lambda: ([], None))

    def test_computer_volume(self):
        Loudspeaker.level, Loudspeaker.muted = 60, False
        with mock.patch.object(voice.pc, "Speaker", Loudspeaker):
            for q, shown, volume, muted in (
                    ("volume up", "Computer volume at 80%, sir.", 80, False), ("tăng âm lượng", "Computer volume at 100%, sir.", 100, False),
                    ("louder", "Computer volume already at 100%, sir.", 100, False), ("volume 35", "Computer volume at 35%, sir.", 35, False),
                    ("mute", "Your computer is now muted, sir.", 35, True), ("mute", "Your computer is already muted, sir.", 35, True),
                    ("quieter", "Your computer is already muted, sir.", 35, True),
                    ("what's the volume", "Your computer is already muted, sir.".replace(" already", ""), 35, True),
                    ("unmute", "Computer volume at 35%, sir.", 35, False), ("what's the volume", "Computer volume at 35%, sir.", 35, False),
                    ("tắt tiếng", "Your computer is now muted, sir.", 35, True), ("volume 50", "Computer volume at 50%, sir.", 50, False),
                    ("volume 0", "Your computer is now muted, sir.", 50, True)):
                self.assertEqual((self.say(None, q)[1], Loudspeaker.level, Loudspeaker.muted), (shown, volume, muted), q)

    def test_every_screen_moves_from_its_own_level(self):
        levels = [100, 60]

        def screens(change):
            levels[:] = map(change, levels)
            return list(levels)
        with mock.patch.object(voice.pc, "screens", screens):
            self.assertEqual(self.say(None, "dim the screen"), (True, "Screen brightness at 80% and 40%, sir.",
                                                                "Screen brightness at 80 percent and 40 percent, sir."))
            self.assertEqual(self.say(None, "độ sáng 30")[1], "Screen brightness at 30%, sir.")
            self.assertEqual(self.say(None, "brightness 30")[1], "Screen brightness already at 30%, sir.")
            self.assertEqual((self.say(None, "what's the brightness")[1], levels), ("Screen brightness at 30%, sir.", [30, 30]))

    def test_misheard_words(self):
        for q, want in (("Volum up", "up"), ("Volume app", "up"), ("Volumn down", "down"), ("Volume dao", "down"), ("Vô lùng đao", "down"), ("giảm ấp lượng.", "down"), ("Vol. up", "up"), ("Tăng am dơm", "up"), ("Tăng âm nhựa.", "up"), ("Giảm em luộm", "down"), ("Lauder", "up")):
            self.assertEqual(knobs.understand(q, voice.fold), (False, V, want, 20), q)
        self.assertIsNone(knobs.understand("This column is done", voice.fold))

    def test_haiku_can_recognise_a_command(self):
        self.assertEqual([knobs.order(t) for t in ("KNOB volume up", "KNOB brightness 40.", "KNOB volume mute", "KNOB brightness mute",
                                                   "Volume up, sir.", "KNOB volume up, sir", "")],
                         [(False, V, "up", 20), (False, S, "set", 40), (False, V, "mute", None), None, None, None, None])
        with mock.patch.object(voice.pc, "Speaker", Loudspeaker), mock.patch.object(voice.brain, "allowed", return_value=True):
            Loudspeaker.level, Loudspeaker.muted = 60, False
            v = voice.Voice()
            v.brain = mock.Mock(ask=mock.Mock(return_value="KNOB volume down"))
            self.assertEqual(v.consider(lambda: None, "Yam luồn nhỏ bớt", lambda: ([], None))[1], "Computer volume at 40%, sir.")

    def test_asks_back_when_unclear(self):
        with mock.patch.object(voice.pc, "Speaker", Loudspeaker):
            for first, second, level in (("Volum, oh", "Up.", 80), ("Volume", "30", 30), ("Âm lượng", "giảm", 40), ("Volume", "volume 70", 70)):
                Loudspeaker.level, Loudspeaker.muted = 60, False
                v = voice.Voice()
                say = lambda q: v.consider(lambda: None, q, lambda: ([], None))
                self.assertEqual(say(first)[:2], (True, "Volume up, down, or a number, sir?"), first)
                self.assertEqual((say(second)[0], Loudspeaker.level), (True, level), second)
                self.assertIsNone(v.asking)
        self.assertIsNone(knobs.unclear("What is the volume of a cube", voice.fold))
        self.assertIsNone(knobs.unclear("Up", voice.fold))

    def test_trouble_with_the_computer_is_said(self):
        with mock.patch.object(voice.pc, "Speaker", side_effect=OSError("x")), mock.patch.object(voice.pc, "screens", return_value=[]):
            self.assertEqual(self.say(None, "volume up")[:2], (False, "I cannot change your computer's volume, sir."))
            self.assertEqual(self.say(None, "brighter")[:2], (False, "I cannot change your computer's brightness, sir."))

    def test_board_only_when_asked(self):
        b = Fake()
        for q, shown, volume in (("lower your volume", "My volume at 40%, sir.", 40), ("mute yourself", "I am now muted, sir.", 0),
                                 ("unmute yourself", "My volume at 40%, sir.", 40), ("nói to lên", "My volume at 60%, sir.", 60)):
            self.assertEqual((self.say(b, q)[1], b.v), (shown, volume), q)
        self.assertEqual(self.say(b, "set your brightness to 0")[1], "My screen at 5%, sir.")


if __name__ == "__main__":
    unittest.main()
