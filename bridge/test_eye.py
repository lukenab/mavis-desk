import sandbox  # noqa: F401  phải đứng trước voice
import unittest
from unittest import mock

import climate
import eye
import knobs
import music
import power
import voice
from test_voice import ITEMS, FakeBoard, FakeBrain, FakeWorker, usage


class Eye(unittest.TestCase):
    def test_understands(self):
        for both, said in ((False, "What is on my screen?|Mavis, what's on the screen|what does my screen show|Explain this error|what does this page say"
                                   "|summarize this article|What am I looking at?|Can you read the text on my screen?|Màn hình đang hiển thị gì"
                                   "|màn hình hiện tại của tôi đang hiển thị gì|hình ảnh đang hiển thị là gì|Hình này là gì vậy|Tóm tắt trang này giúp tui"
                                   "|đọc lỗi này đi|tui đang xem gì vậy|giải thích cái trên màn hình đi"),
                           (True, "What is on both screens?|cả hai màn hình đang hiển thị gì")):
            for s in said.split("|"):
                self.assertIs(eye.understand(s, voice.fold), both, s)
                self.assertFalse(knobs.understand(s, voice.fold) or climate.understand(s, voice.fold) or music.understand(s, voice.fold)
                                 or power.understand(s, voice.fold), s)
        for s in ("Tắt màn hình", "On the screen", "Sleep the screen", "giảm độ sáng màn hình", "What is the brightness of my screen?", "dim the screen",
                  "What is Nexus doing?", "What do I have today?", "Hôm nay có gì", "What is the capital of France?", "mở bài hát này", ""):
            self.assertIsNone(eye.understand(s, voice.fold), s)

    def consider(self, text, *haiku, named=True, curtain=None, board=None, used=62):
        v = voice.Voice()
        v.attach(board or FakeBoard(0))
        v.worker, v.brain, self.sent = FakeWorker(), FakeBrain(*haiku), []
        ask = v.brain.ask
        v.brain.ask = lambda q, c, named=True, records="", images=(): (self.sent.append(list(images)), ask(q, c, named, records))[1]
        with mock.patch.object(eye, "look", side_effect=lambda everything=False: [b"1", b"2"] if everything else [b"1"]) as self.shot, \
             mock.patch.object(power, "curtain", curtain):
            r = v.consider(lambda: None, text, lambda: (ITEMS, usage(used)), named=named)
        return v, r

    def test_sends_one_picture_and_keeps_nothing(self):
        v, r = self.consider("What is on my screen?", "A slide about voice, sir.")
        self.assertEqual((r[1], self.sent), ("A slide about voice, sir.", [[b"1"]]))
        self.assertNotIn("A slide about voice, sir.", [x["a"] for x in v.memory.data["talk"]])
        self.assertIn("Đang xem màn hình", v.link.board.written.decode())
        self.assertTrue(v.looked)
        v.warm()
        self.assertFalse(v.looked)
        self.consider("What is on both screens?", "Two things, sir.")
        self.assertEqual(self.sent, [[b"1", b"2"]])

    def test_haiku_may_ask_to_look(self):
        _, r = self.consider("Is there a typo in my essay here?", "LOOK", "No typo, sir.")
        self.assertEqual((r[1], self.sent), ("No typo, sir.", [[], [b"1"]]))

    def test_no_answer_from_the_picture(self):
        for haiku in ("LOOK", ""):
            self.assertIn("rather not say", self.consider("what is the password on my screen", haiku)[1][1])

    def test_never_looks_without_the_name(self):
        for text, haiku in (("What is on my screen?", "I cannot see it, sir."), ("Is there a typo in my essay here?", "LOOK")):
            self.consider(text, haiku, named=False)
            self.assertEqual((self.shot.call_count, self.sent), (0, [[]]), text)

    def test_stops_before_sending(self):
        class Touched(FakeBoard):
            def write(self, data):
                super().write(data)
                if data.startswith(b"V\t"):
                    self.out += b"HUSH\n"
        self.assertIsNone(self.consider("What is on my screen?", board=Touched(0))[1])
        self.assertEqual(self.sent, [])
        for kw in (dict(curtain=mock.Mock(poll=lambda: None)), dict(used=99)):
            self.assertFalse(self.consider("What is on my screen?", **kw)[1][0])
            self.assertEqual((self.shot.call_count, self.sent), (0, []))


if __name__ == "__main__":
    unittest.main()
