import unittest

import maths


class Maths(unittest.TestCase):
    def test_spoken_sums(self):
        for heard, want in (("17 nhân 24 bằng mấy?", "408"), ("4.729 x 863 bằng bao nhiêu?", "4.081.127"), ("What is 4,729 times 863?", "4,081,127"),
                            ("15 phần trăm của 2 triệu 350 nghìn", "352.500"), ("Căn bậc hai của 2209", "47"), ("12 squared", "144"),
                            ("1234567 chia 89 bằng bao nhiêu", "khoảng 13.871,54"), ("what's 3.125 plus 2", "5.125"), ("3,5 nhân 2", "7"),
                            ("Tính giúp tôi 100 cộng 250 trừ 30", "320"), ("1 chia 3", "khoảng 0,3333"), ("-5 cộng 3", "-2"),
                            ("2 mũ 100", "khoảng 1,27 nhân 10 mũ 30"), ("5 chia 0", "Không chia cho 0 được, cậu ạ.")):
            sum_ = maths.understand(heard)
            self.assertIsNotNone(sum_, heard)
            self.assertTrue(maths.reply(sum_, heard)[1].endswith(want), (heard, maths.reply(sum_, heard)))

    def test_anything_else_is_left_alone(self):
        for heard in ("24/7 là gì", "1/1/2027", "8:30", "2 triệu 350 nhân 2", "100 cộng 10 phần trăm", "Tăng 20 phần trăm", "50", "50 phần trăm",
                      "Mấy giờ rồi", "iPhone 15", "Mười bảy nhân hai mươi bốn", "còn bao nhiêu phần trăm", "3 cộng", "Nhân viên 3 người", "chia cho 3", ""):
            self.assertIsNone(maths.understand(heard), heard)

    def test_carries_on_from_the_last_result(self):
        self.assertEqual(maths.solve(maths.understand("chia cho 3 thì sao", "12")), 4)
        self.assertEqual(maths.solve(maths.understand("cộng thêm 5", "1/3")), maths.Fraction(16, 3))

    def test_only_sums_are_ever_run(self):
        for bad in ("__import__('os')", "9**9**9", "(1).real", "x+1", "sqrt(-4)", "'a'*9", "1e999999*1", "[1]*9", "(-8)**0.5", "1" * 31, ""):
            self.assertFalse(maths.reply(bad, "a")[0], bad)
        self.assertEqual(maths.order("CALC 2 × 3^2"), "2 * 3**2")
        self.assertIsNone(maths.order("Calculus is the study of change, sir."))


if __name__ == "__main__":
    unittest.main()
