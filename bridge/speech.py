"""Đọc câu trả lời thành tiếng bằng ElevenLabs. Khóa được Windows mã hóa (DPAPI), chỉ tài khoản này mở được."""
import ctypes
import hashlib
import json
import os
import re
import unicodedata
import urllib.error
import urllib.request
from ctypes import wintypes
from pathlib import Path

import numpy as np

VOICE_DIR = Path(os.environ.get("MAVIS_DATA") or Path(__file__).resolve().parent.parent / ".voice")
KEY_FILE = VOICE_DIR / "eleven.key"
SAID = VOICE_DIR / "said"  # tiếng đã tạo, câu nào lặp lại thì khỏi tốn credit
LINES = VOICE_DIR / "lines"  # câu báo xong việc, dùng đi dùng lại nên không bao giờ dọn
KEEP = 200                 # số câu giữ lại, khoảng 20 MB
VOICE = "OesJMhCbWg0cas2cELY2"  # Mavis Butler, giọng tự thiết kế
MODEL = "eleven_v4_turbo"       # tiếng về sau khoảng 1 giây; v3 mất 8 giây
QUIET = 450                # biên độ, dưới mức này coi như im lặng (câu đọc có đỉnh khoảng 30000)
RATE, MAX_SECONDS = 16000, 20   # bằng SAY_MAX trong src/audio.h


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def dpapi(name, data):
    src, dst = Blob(len(data), ctypes.create_string_buffer(data, len(data))), Blob()
    if not getattr(ctypes.windll.crypt32, name)(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(dst)):
        raise RuntimeError("Windows không mã hóa hoặc mở được khóa")
    try:
        return ctypes.string_at(dst.data, dst.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.cast(dst.data, ctypes.c_void_p))


def save_key(key, file=None):
    file = file or KEY_FILE
    file.parent.mkdir(exist_ok=True)
    file.write_bytes(dpapi("CryptProtectData", json.dumps([key]).encode()))


def load_key(file=None):
    return json.loads(dpapi("CryptUnprotectData", (file or KEY_FILE).read_bytes()))[0]


def language(text):
    """"vi" nếu câu viết bằng tiếng Việt. Câu tiếng Anh có nhắc một tên Việt vẫn là "en"."""
    words = re.findall(r"[^\W\d_]+", unicodedata.normalize("NFC", text.lower()))
    marked = sum(any(c in "ăâđêôơư" or c in "àáãèéìíòóõùúýĩũ" or "ạ" <= c <= "ỹ" for c in w) for w in words)
    return "vi" if marked * 5 >= len(words) * 2 and marked and "sir" not in words else "en"


def eleven(text, key, model=MODEL, voice=VOICE, timeout=15):
    """PCM 16 bit, 16 kHz, mono"""
    req = urllib.request.Request(f"https://api.elevenlabs.io/v1/text-to-speech/{voice}?output_format=pcm_16000",
                                 json.dumps({"text": text, "model_id": model, "language_code": language(text)}).encode(),
                                 {"xi-api-key": key, "Content-Type": "application/json", "User-Agent": "speech-client"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        try:
            detail = json.loads(e.read())["detail"]
            why = detail if isinstance(detail, str) else detail.get("message") or detail.get("status")
        except (ValueError, KeyError, TypeError, AttributeError):
            why = e.reason
        raise RuntimeError(f"ElevenLabs từ chối ({e.code}): {why}") from None
    except OSError as e:
        raise RuntimeError(f"không kết nối được ElevenLabs ({getattr(e, 'reason', e)})") from None


def tilt(x, points):
    """Chỉnh âm sắc theo các cặp (tần số, dB)."""
    n = len(x) + RATE // 4
    freq, (at, gain) = np.fft.rfftfreq(n, 1 / RATE), zip(*points)
    curve = np.interp(np.log10(np.maximum(freq, 1)), np.log10(at), gain)
    return np.fft.irfft(np.fft.rfft(x, n) * 10 ** (curve / 20), n)[:len(x)]


def machine(pcm):
    """Lớp máy móc nhẹ kiểu Jarvis: giọng chồng nhau, vang ống kim loại, chút dội phòng."""
    x = np.frombuffer(pcm[:len(pcm) // 2 * 2], "<i2") / 32768
    if not x.size or not np.abs(x).max():
        return pcm
    x = tilt(x, [(20, -40), (110, -12), (180, 0), (900, 0), (2600, 4), (5000, 3), (7900, 0)])
    n = np.arange(len(x))
    y = x.copy()
    for ms, depth, hz, phase in ((11, .9, .31, 0), (17, 1.1, .23, 2)):
        late = (ms + depth * np.sin(2 * np.pi * hz * n / RATE + phase)) * RATE / 1000
        y += .22 * np.interp(n - late, n, x, left=0)
    d = int(.0042 * RATE)
    pipe = y.copy()
    pipe[d:] += .18 * y[:-d]
    pipe[2 * d:] += .18 ** 2 * y[:-2 * d]
    y = np.tanh(1.6 * pipe / np.abs(pipe).max())
    m = RATE // 4
    echo = np.random.default_rng(1).normal(size=m) * np.exp(-6 * np.arange(m) / m)
    echo /= np.sqrt((echo ** 2).sum())
    size = len(y) + m
    room = np.fft.irfft(np.fft.rfft(y, size) * np.fft.rfft(echo, size), size)
    y = np.pad(y, (0, m)) + .10 * tilt(room, [(20, -40), (300, -6), (1500, 0), (7900, -3)])
    return (y * .92 / np.abs(y).max() * 32767).astype("<i2").tobytes()


def trim(pcm):
    """Bỏ phần gần như im lặng ở cuối câu, để đọc xong là mic mở lại ngay."""
    x = np.frombuffer(pcm, "<i2").astype(float)
    loud = np.flatnonzero(np.abs(x) > QUIET)
    fade = RATE // 20
    if not loud.size or loud[-1] + fade >= len(x):
        return pcm
    x = x[:loud[-1] + fade]
    x[-fade:] *= np.linspace(1, 0, fade)
    return x.astype("<i2").tobytes()


def say(text, folder=None):
    """Tiếng đã xử lý, sẵn sàng gửi sang board. folder: nơi giữ tiếng, mặc định là SAID."""
    folder = folder or SAID
    file = folder / (hashlib.sha1(f"{VOICE}|{MODEL}|1|{text}".encode()).hexdigest() + ".pcm")
    if file.exists():
        file.touch()
        return trim(file.read_bytes())
    pcm = machine(eleven(text, load_key(), timeout=8))[:RATE * 2 * MAX_SECONDS]
    folder.mkdir(parents=True, exist_ok=True)
    file.write_bytes(pcm)
    if folder == SAID:
        for old in sorted(SAID.glob("*.pcm"), key=lambda f: f.stat().st_mtime)[:-KEEP]:
            old.unlink(missing_ok=True)
    return trim(pcm)
