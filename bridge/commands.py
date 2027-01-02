"""Các câu lệnh ngắn để bộ nhận giọng so thẳng với tiếng nói, dùng khi Whisper viết ra chữ không hiểu được ("Tak malam").
Mỗi nghĩa có vài cách nói. Nghĩa "" là câu bẫy: gần giống lệnh nhưng không phải lệnh, thắng thì coi như không nghe ra gì."""

PHRASES = {
    "vi": {
        "tắt máy lạnh": ["Tắt máy lạnh", "Tắt máy lạnh đi", "Tắt điều hòa"],
        "bật máy lạnh": ["Bật máy lạnh", "Bật máy lạnh lên", "Mở máy lạnh", "Bật điều hòa"],
        "tăng âm lượng": ["Tăng âm lượng"],
        "giảm âm lượng": ["Giảm âm lượng"],
        "tăng độ sáng": ["Tăng độ sáng"],
        "giảm độ sáng": ["Giảm độ sáng"],
        "mở youtube": ["Mở YouTube"],
        "bài tiếp theo": ["Bài tiếp theo", "Chuyển bài"],
        "tạm dừng nhạc": ["Tạm dừng nhạc", "Dừng nhạc", "Tắt nhạc"],
        "phát tiếp": ["Phát tiếp"],
        "tắt màn hình": ["Tắt màn hình", "Tắt màn hình chính"],
        "mở màn hình": ["Mở màn hình", "Bật màn hình"],
        "chế độ hồ cá": ["Chuyển sang chế độ hồ cá", "Chế độ hồ cá", "Mở hồ cá", "Chuyển hồ cá", "Chuyển sang hồ cá", "Chuyển qua hồ cá", "Bật hồ cá", "Vào hồ cá"],
        "thoát hồ cá": ["Thoát hồ cá", "Tắt hồ cá", "Về màn hình chính", "Chuyển về màn hình chính", "Trở về màn hình chính", "Quay lại màn hình chính"],
        "cho cá ăn": ["Cho cá ăn"],
        "": ["Đừng tắt máy lạnh", "Đừng bật máy lạnh", "Tắt máy tính", "Bật máy tính",
             "Tắt máy giặt", "Bật máy giặt", "Máy lạnh hư rồi",
             "Đừng chuyển hồ cá", "Đừng mở hồ cá", "Đừng thoát hồ cá"],
    },
    "en": {
        "turn off the ac": ["Turn off the AC", "Turn the AC off", "AC off"],
        "turn on the ac": ["Turn on the AC", "Turn the AC on", "AC on"],
        "volume up": ["Volume up"],
        "volume down": ["Volume down"],
        "open youtube": ["Open YouTube"],
        "next song": ["Next song"],
        "pause the music": ["Pause the music", "Stop the music"],
        "resume the music": ["Resume the music"],
        "turn off the screen": ["Turn off the screen", "Sleep the screen"],
        "turn on the screen": ["Turn on the screen", "On the screen", "Wake up the screen"],
        "aquarium mode": ["Aquarium mode", "Switch to aquarium mode", "Show the aquarium"],
        "exit the aquarium": ["Exit the aquarium", "Close the aquarium", "Go to the home screen", "Back to the home screen"],
        "feed the fish": ["Feed the fish"],
        "": ["Don't turn off the AC", "Don't turn on the AC", "Turn off the light", "Turn on the light"],
    },
}
ENOUGH = -2.5   # điểm trung bình mỗi chữ (log xác suất) phải trên mức này; câu không phải lệnh đo được dưới -2,9
CLEAR = 2.5     # tổng điểm cả câu phải hơn nghĩa đứng nhì chừng này
LONGEST = 3.5   # giây tiếng nói; dài hơn thì không phải lệnh ngắn


def subject(meaning):
    for words, name in ((("máy lạnh",), "máy lạnh"), ((" ac",), "ac"), (("âm lượng",), "âm lượng"), (("volume",), "volume"), (("độ sáng",), "độ sáng")):
        if any(w in " " + meaning for w in words):
            return name
    return ""


def choose(scores):
    """scores: [(tổng điểm, điểm trung bình, nghĩa)]. So bằng tổng, vì trung bình che mất một chữ "đừng" không khớp. Trả về nghĩa khớp rõ, hoặc chỉ tên thứ cần chỉnh nếu chưa rõ bật hay tắt, hoặc ""."""
    best = {}
    for total, mean, meaning in scores:
        best[meaning] = max((total, mean), best.get(meaning, (-999, -99)))
    ranked = sorted(best.items(), key=lambda kv: -kv[1][0])
    (first, (top, mean)), (second, (next_one, _)) = ranked[:2]
    if not first or mean < ENOUGH:
        return ""
    if top - next_one >= CLEAR:
        return first
    return subject(first) if subject(first) == subject(second) else ""
