import queue
import sandbox  # noqa: F401  phải đứng trước voice
import time
import unittest
from unittest import mock

import music
import voice
from test_voice import ITEMS, FakeBoard, FakeBrain, FakeWorker, usage

VIDEO = ('{"videoRenderer":{"videoId":"%s","thumbnail":{},"title":{"runs":[{"text":"%s"}]},"x":{"y":1}}}')


class Words(unittest.TestCase):
    def test_understands(self):
        for op, said in dict(
                open="Mở YouTube|Mavis, open YouTube.|Mở du dụng|mở youtube trên chrome|Mở YouTube lên đi",
                next="Bài tiếp theo|Chuyển bài đi|chuyển bài khác|next song please|skip this song|play the next song",
                previous="bài trước|quay lại bài trước|previous song", resume="phát tiếp|resume|bật lại nhạc|keep playing",
                pause="Tạm dừng|Dừng nhạc lại|Tắt nhạc đi|pause|stop the music").items():
            for s in said.split("|"):
                self.assertEqual(music.understand(s, voice.fold), (op, ""), s)
        for said, name in (("Mở bài Lạc Trôi", "Lạc Trôi"), ("Bật bài hát Nơi này có anh trên YouTube", "Nơi này có anh"),
                           ("mở nhạc Trịnh", "nhạc Trịnh"), ("Play Shape of You by Ed Sheeran, please", "Shape of You by Ed Sheeran"),
                           ("mở Lạc Trôi trên youtube", "Lạc Trôi"), ("mở bài Đi về nhà đi", "Đi về nhà"),
                           ("bật nhạc lên đi", ""), ("play some music", "")):
            self.assertEqual(music.understand(said, voice.fold), ("play", name), said)

    def test_leaves_other_talk_alone(self):
        for s in ("Mở bài tập toán", "Bật máy lạnh", "Tắt máy lạnh", "Mở loa", "Bật tiếng", "Tắt tiếng", "tăng âm lượng", "Bài này khó quá",
                  "turn off the AC", "What's the last song I asked for?", "stop talking about it", "Bật đèn", "next meeting", "tiếp tục đi",
                  "What should I do next?", "What is Nexus doing?", ""):
            self.assertIsNone(music.understand(s, voice.fold), s)

    def test_haiku_orders(self):
        self.assertEqual([music.order(t) for t in ("PLAY Lạc Trôi Sơn Tùng M-TP", "MUSIC next.", "MUSIC explode", "Playing it, sir.", "PLAY ", "")],
                         [("play", "Lạc Trôi Sơn Tùng M-TP"), ("next", ""), None, None, None, None])

    def test_first_video(self):
        page = '{"videoRenderer":{"videoId":"broken12345"' + "," + VIDEO % ("Llw9Q6akRo4", "Lạc \\u0022Trôi\\u0022") + VIDEO % ("aaaaaaaaaaa", "khác")
        self.assertEqual(music.first_video(page), ("https://www.youtube.com/watch?v=Llw9Q6akRo4&list=RDLlw9Q6akRo4", 'Lạc "Trôi"'))
        self.assertIsNone(music.first_video("<html>"))

    def test_short_title(self):
        for title, name in (("LẠC TRÔI | OFFICIAL MUSIC VIDEO | SƠN TÙNG M-TP", "Lạc Trôi"), ("(Official)", "(Official)"),
                            ("Ed Sheeran - Shape of You (Official Music Video)", "Ed Sheeran - Shape of You")):
            self.assertEqual(music.short(title), name)
        self.assertLessEqual(len(music.short("rất dài " * 30)), 60)


class Talk(unittest.TestCase):
    def say(self, text, *haiku, playing=(), found=("URL", "Lạc Trôi"), used=62, again=None):
        """Gọi tên kèm một câu. Trả về (chữ gửi board, những gì đã làm với trình phát)."""
        did = []

        def control(op, ids=()):
            did.append((op, *ids))
            return list(playing)
        v, board = voice.Voice(), FakeBoard(0, muted=True)
        heard = [dict(speech=True, tail=.9), dict(text="Mavis, " + text), dict(text="Mavis, " + text)]
        if again:
            heard += [dict(speech=True, tail=.9), dict(text=again), dict(text=again)]
        v.worker = v.ear.worker = FakeWorker(*heard)
        v.brain = self.brain = FakeBrain(*haiku)
        board.said = [bytes(8000)] * (2 if again else 1)
        v.attach(board)
        with mock.patch.object(voice, "PYTHON", mock.Mock(exists=lambda: True)), mock.patch.object(voice, "MODEL", mock.Mock(exists=lambda: True)), \
             mock.patch.object(voice.wake, "POLL", 0), mock.patch.object(voice, "FOLLOW", .3 if again else .05), \
             mock.patch.object(music, "control", control), mock.patch.object(music, "search", lambda n: did.append(("search", n)) or found), \
             mock.patch.object(music, "show", lambda url="HOME", title="": did.append(("show", url))):
            end = time.time() + .7
            while time.time() < end:
                v.overhear(board, lambda: None, lambda: (ITEMS, usage(used)))
                time.sleep(.005)
            done = queue.Queue()
            v.player.jobs.put(lambda: done.put(1))
            done.get(timeout=2)
        return board.written.decode(errors="replace"), did

    def test_plays_a_song_with_the_name_mended(self):
        sent, did = self.say("mở bài lạc trời", "PLAY Lạc Trôi Sơn Tùng M-TP", playing=["Chrome"])
        self.assertIn("\tPlaying Lạc Trôi, sir.", sent)
        self.assertEqual(did, [("hold",), ("search", "Lạc Trôi Sơn Tùng M-TP"), ("show", "URL")])  # bài cũ không phát lại
        for haiku, used in ((RuntimeError("mất mạng"), 62), ("I cannot, sir.", 62), ("", 99)):
            self.assertIn(("search", "lạc trời"), self.say("mở bài lạc trời", haiku, used=used)[1])
        self.assertIn("could not find", self.say("mở bài lạc trời", "", found=None)[0])

    def test_music_comes_back_after_an_answer(self):
        self.assertEqual(self.say("what is Nexus doing?", playing=["Chrome", "Spotify"])[1], [("hold",), ("resume", "Chrome", "Spotify")])
        self.assertEqual(self.say("what is Nexus doing?")[1], [("hold",)])

    def test_controls(self):
        sent, did = self.say("bài tiếp theo", playing=["Chrome"])
        self.assertTrue("Next one, sir." in sent and did == [("hold",), ("next", "Chrome")] and not self.brain.asked)
        sent, did = self.say("tạm dừng nhạc", playing=["Chrome"])
        self.assertTrue("Paused, sir." in sent and did == [("hold",)], did)
        self.assertIn("Nothing is playing, sir.", self.say("bài tiếp theo")[0])
        self.assertEqual(self.say("mở YouTube")[1], [("hold",), ("show", "HOME")])
        self.assertEqual(self.say("chiến bài", "MUSIC next", playing=["Chrome"])[1], [("hold",), ("next", "Chrome")])

    def test_asks_which_song(self):
        sent, did = self.say("mở nhạc", "PLAY Nơi này có anh", again="Nơi này có anh")
        self.assertIn("Which song, sir?", sent)
        self.assertEqual(did, [("hold",), ("look",), ("search", "Nơi này có anh"), ("show", "URL")])


if __name__ == "__main__":
    unittest.main()
