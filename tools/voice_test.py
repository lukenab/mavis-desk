"""Bài đọc thử: đo mic của board và Whisper nghe đúng bao nhiêu, mất bao lâu.

Chạy bằng .voice/env/Scripts/python.exe. Đoạn thu nằm ở .voice/test (không vào git, không gửi đi đâu).
"""
import json
import os
import re
import sys
import time
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VOICE = ROOT / ".voice"
sys.path.insert(0, str(ROOT / "bridge"))
import numpy as np

from voice_worker import load_model, transcribe

SECONDS = 6
HINTS = {"vi": "Nexus, EXE201, hạn mức, phiên, Mavis, Claude", "en": "Nexus, EXE201, Mavis, Claude"}
SENTENCES = [
    "Còn bao nhiêu hạn mức",
    "Nexus đang làm gì",
    "Hôm nay nhóm mình có việc gì trên Jira",
    "Hạn mức tuần này khi nào làm mới",
    "Có bao nhiêu phiên đang chạy",
    "Chạy test cho dự án Nexus",
    "Tóm tắt giúp tui các commit hôm nay",
    "Tắt âm báo tới bảy giờ sáng mai",
]


def words(text):
    return re.sub(r"[^\w\s]", " ", text.lower()).split()


def errors(ref, hyp):
    """Số từ sai, thiếu, thừa (khoảng cách Levenshtein theo từ)."""
    row = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, row[0] = row[0], i
        for j, h in enumerate(hyp, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (r != h))
    return row[-1]


def level(pcm):
    """(đỉnh, trung bình) theo dBFS; 0 là lớn nhất."""
    x = pcm.astype(np.float64) / 32768
    x = x - x.mean()
    return [round(float(20 * np.log10(max(v, 1e-6))), 1) for v in (np.abs(x).max(), np.sqrt((x * x).mean()))]


def pause_bridge():
    """Cầu nối đang giữ cổng USB: tắt đi, trả về hàm mở lại."""
    import psutil
    script = str(ROOT / "bridge" / "mavis.py").lower()
    found = [p for p in psutil.process_iter(["cmdline"])
             if any(a.lower() == script for a in p.info["cmdline"] or [])]
    for p in found:
        p.terminate()
    psutil.wait_procs(found, 5)
    link = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/MAVIS.lnk"
    return lambda: os.startfile(link) if found and link.exists() else None


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    import mavis
    import mic
    print("Đang mở mô hình, chờ chút...")
    model, device = load_model()
    resume = pause_bridge()
    try:
        run(model, device, mavis.find_board(), mic)
    finally:
        resume()


def run(model, device, board, mic):
    if not board:
        sys.exit("Không thấy board. Cậu kiểm tra cáp, rồi chạy lại.")
    out = VOICE / "test"
    out.mkdir(exist_ok=True)
    print(f"\nMô hình chạy trên {device}. Có {len(SENTENCES)} câu, cậu ngồi như bình thường và nói giọng bình thường.")
    print("Mỗi câu: bấm Enter, thấy ĐỌC ĐI (đèn board đỏ) thì đọc. Gõ q rồi Enter để dừng.\n")
    results = []
    for i, ref in enumerate(SENTENCES, 1):
        if input(f'[{i}/{len(SENTENCES)}] "{ref}"  -> Enter: ').strip().lower() == "q":
            break
        pcm = np.frombuffer(mic.record(board, SECONDS, lambda: print(f"    ĐỌC ĐI ({SECONDS} giây)...")), dtype="<i2")
        with wave.open(str(out / f"{i}.wav"), "wb") as w:
            w.setparams((1, 2, 16000, 0, "NONE", ""))
            w.writeframes(pcm.tobytes())
        began = time.time()
        hyp = transcribe(model, pcm, HINTS)
        took = time.time() - began
        bad, total = errors(words(ref), words(hyp)), len(words(ref))
        print(f"    Nghe được: {hyp or '(không nghe thấy gì)'}\n    Sai {bad}/{total} từ, xử lý {took:.1f} giây\n")
        results.append(dict(ref=ref, hyp=hyp, errors=bad, words=total, seconds=round(took, 2),
                            level=level(pcm)))
    board.close()
    (out / "result.json").write_text(json.dumps(dict(device=device, results=results), ensure_ascii=False, indent=1),
                                     encoding="utf-8")
    if results:
        bad, total = sum(r["errors"] for r in results), sum(r["words"] for r in results)
        print(f"Xong. Đúng {max(0, 100 * (1 - bad / total)):.0f}% số từ. Cậu quay lại báo tui nhé.")


if __name__ == "__main__":
    main()
