import sandbox  # noqa: F401  phải đứng trước voice
import unittest
from unittest import mock

import climate
import knobs
import music
import power
import tank
import voice


class Tank(unittest.TestCase):
    def test_understands(self):
        for op, said in {"in": "Chuyển hồ cá|Chuyển sang hồ cá|chuyển qua hồ cá đi|Chuyện hộp cá|Chuyển hồ cát|Chuyển sang chế độ hồ cá|Mavis, chuyển sang chế độ hồ cá đi|mở hồ cá|bật hồ cá lên|Hồ cá|chế độ bể cá|cho tôi xem hồ cá|"
                               "Aquarium mode|Switch to aquarium mode.|show the fish tank|open the aquarium please|turn on the aquarium|Fish tank mode",
                         "out": "Thoát hồ cá|tắt chế độ hồ cá|thoát khỏi hồ cá đi|về màn hình chính|chuyển về màn hình chính|Trở về màn hình chính|quay lại màn hình chính đi|Vì màn hình chín|về màng hình chính|Exit aquarium|close the fish tank|"
                                "turn off the aquarium|Go back to the home screen|switch to normal mode|go home",
                         "feed": "Cho cá ăn|cho cá ăn đi|Feed the fish|Mavis, feed the fish please|rải thức ăn cho cá"}.items():
            for s in said.split("|"):
                self.assertEqual(tank.understand(s, voice.fold), op, s)
                self.assertFalse(power.understand(s, voice.fold) or knobs.understand(s, voice.fold) or climate.understand(s, voice.fold)
                                 or music.understand(s, voice.fold), s)
        for s in ("Đừng cho cá ăn", "Cá ăn gì", "How often should I feed the fish?", "What is an aquarium?", "Hồ Chí Minh", "Ho", "Tắt màn hình", "Mở màn hình", "Tắt màn hình chính", "Màn hình chính là gì", "Đừng về màn hình chính",
                  "Mở nhạc", "on the screen", "Fish", "Tối nay ăn cá", "Mở bài Hồ cá", "Tôi muốn mua hồ cá", "Đóng cửa", "Chuyển bài", "Chuyển tiền", "Đừng chuyển hồ cá", ""):
            self.assertIsNone(tank.understand(s, voice.fold), s)

    def test_haiku_orders(self):
        self.assertEqual([tank.order(t) for t in ("TANK in", "TANK feed.", "TANK", "Tanks are heavy, sir.")], ["in", "feed", None, None])

    def test_tells_the_board(self):
        v = voice.Voice()
        v.link = mock.Mock(request=mock.Mock(return_value=b"TANK 1"))
        self.assertTrue(v.aquarium("in")[0])
        v.link.request.assert_called_with(b"TANK\t1\n", b"TANK ")
        v.aquarium("feed")
        v.link.request.assert_called_with(b"TANK\t2\n", b"TANK ")
        v.link.request = mock.Mock(side_effect=TimeoutError)
        self.assertFalse(v.aquarium("out")[0])  # firmware cũ chưa biết lệnh này


if __name__ == "__main__":
    unittest.main()
