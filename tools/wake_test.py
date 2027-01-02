"""Thử thư viện livekit-wakeword qua mic của board: mẫu "Hey Jarvis" bắt được bao nhiêu lần gọi, lúc yên tĩnh và lúc có nhạc.

Chạy bằng .voice/env/Scripts/python.exe. Bản thu nằm ở .voice/wake (không vào git, không gửi đi đâu).
--check: chỉ nghe thử 5 giây, không lưu gì.
--mavis: chấm mẫu "Mavis" tại chỗ, 10 lần yên tĩnh rồi 10 lần có nhạc.
"""
import json
import sys
import time
import wave

import numpy as np

from voice_test import VOICE, pause_bridge  # đã thêm thư mục bridge vào sys.path

OUT = VOICE / "wake"
RATE, SLOT = 16000, 3.0
GAIN = 20          # mic của board thu rất nhỏ
FIRE = 0.5         # mức coi như đã nghe thấy tên
OTHER = ["Hôm nay trời đẹp quá", "Hey service", "Play some jazz music", "What is on my screen", "Mai mình họp nhóm nhé", "How are you today"]
PARTS = [
    ("yen-mavis", "TẮT NHẠC. Mỗi lần thấy NÓI thì nói câu đó, giọng và chỗ ngồi như bình thường.", ["Mavis"] * 10 + ["Hey Mavis"] * 5),
    ("yen-khac", "Vẫn yên tĩnh. Các câu này không phải gọi tên.", OTHER),
    ("yen-jarvis", "Vẫn yên tĩnh. Câu mượn để thử thư viện, tên trợ lý vẫn là Mavis.", ["Hey Jarvis"] * 5),
    ("nhac-mavis", "MỞ một bài có lời, âm lượng như cậu hay nghe.", ["Mavis"] * 10 + ["Hey Mavis"] * 5),
    ("nhac-jarvis", "Vẫn để nhạc. Câu mượn để thử thư viện.", ["Hey Jarvis"] * 5),
    ("nhac-im", "Vẫn để nhạc. Lần này cậu IM LẶNG 30 giây.", [None] * 10),
]

TRY = [
    ("thu-yen", "TẮT NHẠC. Thấy NÓI thì đọc rõ hai tiếng: MA - VIS (không có âm r).", ["Mavis (ma-vis)"] * 10),
    ("thu-nhac", "MỞ một bài có lời, âm lượng như cậu hay nghe.", ["Mavis (ma-vis)"] * 10),
]


def loud(pcm):
    return np.clip(pcm.astype(np.float32) / 32768 * GAIN, -1, 1)


class Ear:
    def __init__(self, board):
        import mic
        self.link, self.at = mic.Link(board), 0

    def read(self):
        got = self.link.hear(self.at)
        if got is None:
            self.at = 0
            return None
        at, data = got
        self.at = at + len(data) // 2
        return np.frombuffer(data, dtype="<i2")

    def catch_up(self):
        """Chờ board mở mic, bỏ tiếng cũ, bắt đầu từ lúc này."""
        end = time.time() + 8
        while time.time() < end:
            pcm = self.read()
            if pcm is not None and len(pcm) <= RATE // 4:
                return
            time.sleep(0.1)
        raise SystemExit("Board đang không nghe. Cậu bật gọi tên trong Cài đặt của board rồi chạy lại.")


def listen(ear, model, seconds):
    got, best, end = [], 0.0, time.time() + seconds
    while time.time() < end:
        time.sleep(0.1)
        pcm = ear.read()
        if pcm is not None and len(pcm):
            got.append(pcm)
            best = max(best, *model.predict(loud(pcm)).values())
    return (np.concatenate(got) if got else np.zeros(0, dtype="<i2")), best


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    from livekit.wakeword import WakeWordModel

    import mavis
    own = "--mavis" in sys.argv
    parts, title = (TRY, "Mavis") if own else (PARTS, "Jarvis")
    model = WakeWordModel(models=[OUT / ("mavis.onnx" if own else "hey_jarvis.onnx")])
    resume = pause_bridge()
    board = None
    try:
        board = mavis.find_board()
        if not board:
            raise SystemExit("Không thấy board. Cậu kiểm tra cáp rồi chạy lại.")
        ear = Ear(board)
        ear.catch_up()
        if "--check" in sys.argv:
            pcm, best = listen(ear, model, 5)
            print(f"Nghe được {len(pcm) / RATE:.1f} giây, điểm cao nhất {best:.2f}")
            return
        result = {}
        print(f"\nCó {len(parts)} phần, khoảng {1 if own else 5} phút. Trong lúc thử, Mavis tạm nghỉ. Bấm Ctrl+C để dừng.")
        for n, (name, intro, lines) in enumerate(parts, 1):
            input(f"\n=== Phần {n}/{len(parts)}: {intro}\n    Sẵn sàng thì bấm Enter: ")
            model.reset()
            ear.catch_up()
            sound, rows = [], []
            for i, line in enumerate(lines, 1):
                print(f"  [{i}/{len(lines)}] " + (f"NÓI: {line}" if line else "im lặng..."), end="", flush=True)
                pcm, best = listen(ear, model, SLOT)
                print(f"   {f'(nghe ra {title})' if best >= FIRE else ''} {best:.2f}")
                rows.append(dict(say=line, start=sum(map(len, sound)), length=len(pcm), score=round(best, 3)))
                sound.append(pcm)
            with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
                w.setparams((1, 2, RATE, 0, "NONE", ""))
                w.writeframes(np.concatenate(sound).tobytes())
            result[name] = rows
            (OUT / ("thu.json" if own else "result.json")).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
        hit = lambda k: f"{sum(r['score'] >= FIRE for r in result[k])}/{len(result[k])}"
        if own:
            print(f"\nMavis lúc yên tĩnh: {hit('thu-yen')}, lúc có nhạc: {hit('thu-nhac')}. Cậu tắt nhạc rồi quay lại báo tui nhé.")
            return
        print(f"\nHey Jarvis lúc yên tĩnh: {hit('yen-jarvis')}, lúc có nhạc: {hit('nhac-jarvis')}")
        print(f"Nhận nhầm: câu khác {hit('yen-khac')}, chỉ có nhạc {hit('nhac-im')}, gọi Mavis {hit('yen-mavis')} và {hit('nhac-mavis')}")
        print("Xong. Cậu tắt nhạc rồi quay lại báo tui nhé.")
    except KeyboardInterrupt:
        print("\nĐã dừng.")
    finally:
        if board:
            board.close()
        resume()


if __name__ == "__main__":
    main()
