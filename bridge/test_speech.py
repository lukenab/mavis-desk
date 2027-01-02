import sandbox  # noqa: F401 (phải đứng đầu)
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

import memory
import speech


class Speech(unittest.TestCase):
    def test_never_touches_the_real_folder(self):
        self.assertNotIn(".voice", str(speech.KEY_FILE))
        self.assertNotIn(".voice", str(memory.FILE))

    def test_key_is_encrypted_on_disk(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(speech, "KEY_FILE", Path(d) / "k/eleven.key"):
            speech.save_key("bi-mat-123")
            self.assertNotIn(b"bi-mat", speech.KEY_FILE.read_bytes())
            self.assertEqual(speech.load_key(), "bi-mat-123")

    def test_eleven_error_is_readable(self):
        for body, want in ((b'{"detail":{"status":"x","message":"can goi tra tien"}}', "can goi tra tien"), (b"<html>", "Payment")):
            err = speech.urllib.error.HTTPError("u", 402, "Payment", {}, io.BytesIO(body))
            with mock.patch.object(speech.urllib.request, "urlopen", side_effect=err):
                with self.assertRaisesRegex(RuntimeError, want):
                    speech.eleven("a", "k")

    def test_reads_in_the_language_of_the_answer(self):
        for text, want in (("Nghe cậu buồn, tôi cũng thấy lo. Mở nhạc nhẹ nhé?", "vi"), ("10, thưa cậu.", "vi"), ("Nghỉ đi.", "vi"),
                           ("Canberra, sir.", "en"), ("Playing Lạc Trôi, sir.", "en"), ("10, sir.", "en"), ("", "en"),
                           ("Your next task is Báo cáo SWP391, due on Monday at nine", "en")):
            self.assertEqual(speech.language(text), want, text)
        with mock.patch.object(speech.urllib.request, "urlopen") as net:
            speech.eleven("Nghỉ một chút nhé.", "k")
        self.assertIn(b'"language_code": "vi"', net.call_args[0][0].data)

    def test_same_sentence_is_paid_once(self):
        tone = (np.sin(np.arange(16000) / 8) * 9000).astype("<i2").tobytes()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(speech, "SAID", Path(d) / "said"), \
             mock.patch.object(speech, "load_key", return_value="k"), mock.patch.object(speech, "KEEP", 2), \
             mock.patch.object(speech, "eleven", return_value=tone) as made:
            first = speech.say("Hello, sir.")
            self.assertEqual(first, speech.say("Hello, sir."))
            self.assertEqual(made.call_count, 1)
            for t in "abc":
                speech.say(t)
            self.assertEqual(len(list(speech.SAID.iterdir())), 2)
            for t in "abc":
                speech.say(t, Path(d) / "lines")
            self.assertEqual(len(list((Path(d) / "lines").iterdir())), 3)  # câu báo xong việc thì không dọn
        self.assertEqual(len(speech.machine(tone)), 32000 + 8000)  # thêm 0,25 giây tiếng dội
        self.assertTrue(32000 < len(first) < 40000)  # bớt đoạn dội đã tắt hẳn
        self.assertLessEqual(np.abs(np.frombuffer(first, "<i2")).max(), 30200)
        self.assertEqual(speech.machine(bytes(100)), bytes(100))

    def test_no_silence_after_last_word(self):
        word, quiet = np.full(16000, 9000, "<i2"), np.full(8000, 60, "<i2")
        pcm = speech.trim(np.concatenate([word, quiet, word, quiet]).tobytes())  # chỗ ngừng giữa câu vẫn còn
        self.assertEqual(len(pcm) // 2, 40000 + 800 - 1)
        self.assertEqual(speech.trim(bytes(200)), bytes(200))


if __name__ == "__main__":
    unittest.main()
