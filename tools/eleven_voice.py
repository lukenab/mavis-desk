"""Lưu khóa ElevenLabs rồi thử giọng Mavis Butler qua API (khoảng 55 credit mỗi lần).

python tools/eleven_voice.py           dùng khóa đã lưu, chưa có thì hỏi
python tools/eleven_voice.py --key     nhập khóa khác
"""
import getpass
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "bridge"))
import speech

SAMPLE = "Good evening, sir. Your five-hour window stands at thirty-seven percent. Nexus is still running its tests."


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if "--key" in sys.argv or not speech.KEY_FILE.exists():
        print("Dán khóa rồi bấm Enter. Chữ sẽ không hiện ra, đó là bình thường.")
        key = getpass.getpass("API key: ").strip()
        if not key:
            sys.exit("Chưa có khóa.")
    else:
        key = speech.load_key()
    out = ROOT / ".voice/test"
    out.mkdir(parents=True, exist_ok=True)
    began = time.time()
    try:
        pcm = speech.machine(speech.eleven(SAMPLE, key))
    except RuntimeError as e:
        sys.exit(f"{e}\nChưa được, khóa chưa lưu.")
    with wave.open(str(out / "butler.wav"), "wb") as w:
        w.setparams((1, 2, speech.RATE, 0, "NONE", ""))
        w.writeframes(pcm)
    print(f"Xong, chờ {time.time() - began:.1f} giây. Tiếng mẫu: {out / 'butler.wav'}")
    speech.save_key(key)
    print("Khóa dùng được, đã lưu.")


if __name__ == "__main__":
    main()
