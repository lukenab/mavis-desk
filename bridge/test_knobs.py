"""python -m unittest discover -s bridge"""
import sandbox  # noqa: F401 (phải đứng đầu)
import unittest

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
                    self.assertEqual(knobs.understand(q, voice.fold), want, q)

    def test_leaves_the_rest_alone(self):
        for q in ("How bright is the sun?", "What is Nexus doing?", "Tắt âm báo tới 7 giờ sáng mai", "What time is it?", "Tắt màn hình", "",
                  "Turn off the screen", "Turn it off", "Còn bao nhiêu hạn mức", "How much of my limit is left?", "Sáng nay tôi có gì",
                  "Who invented the speaker?", "Tôi học tiếng Anh", "Mở nhạc đi", "What do I have today?", "Hôm nay tôi có việc gì", "Tối nay",
                  "Volume and brightness up", "Volume 20 or 30", "Lower", "Tôi đi", "Tối qua", "Nhớ lại đi", "How are you", "The dark side", "Up", "It is a bit much"):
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


class Adjust(unittest.TestCase):
    def say(self, board, q):
        v = voice.Voice()
        v.link = board
        return v.consider(lambda: None, q, lambda: ([], None))[1:]

    def test_changes_and_reports_the_real_level(self):
        b = Fake()
        for q, shown, volume in (("volume up", "Volume at 80%, sir.", 80), ("volume up", "Volume at 100%, sir.", 100),
                                 ("louder", "Volume already at 100%, sir.", 100), ("set the volume to 35", "Volume at 35%, sir.", 35),
                                 ("mute", "Muted, sir.", 0), ("mute", "Already muted, sir.", 0), ("quieter", "Already muted, sir.", 0),
                                 ("what's the volume", "I am muted, sir.", 0), ("unmute", "Volume at 35%, sir.", 35),
                                 ("turn it down", "Volume at 20%, sir.", 20), ("turn it down", "Volume at 10%, sir.", 10),
                                 ("turn it down", "Volume already at 10%, sir.", 10), ("tăng âm lượng 50", "Volume at 50%, sir.", 50),
                                 ("tăng âm lượng 20", "Volume at 70%, sir.", 70), ("volume 0", "Muted, sir.", 0)):
            self.assertEqual((self.say(b, q)[0], b.v), (shown, volume), q)
        self.assertEqual(b.b, 78)
        self.assertEqual(self.say(b, "brighter"), ("Brightness at 100%, sir.", "Brightness at 100 percent, sir."))
        self.assertEqual(self.say(b, "brightness 0")[0], "Brightness at 5%, sir.")
        self.assertEqual(b.v, 0)


if __name__ == "__main__":
    unittest.main()
