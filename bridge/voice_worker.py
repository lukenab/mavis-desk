"""Tiến trình nghe giọng nói, chạy bằng .voice/env để tách thư viện nặng khỏi cầu nối.

Nhận qua stdin: một dòng JSON, kèm n byte PCM 16 bit 16 kHz nếu có. Trả lời mỗi lệnh một dòng JSON.
  {"op": "audio", "reset": bool, "n": byte}  -> {"speech": bool, "tail": giây im sau tiếng nói cuối}
  {"op": "command", "named": bool}  -> {"text": câu lệnh khớp nhất với tiếng vừa nghe, "" nếu không có}
  {"op": "name"}  -> {"ways": [các cách nghe đầu câu khi có gợi ý tên], "fit": tiếng khớp với "Mavis" tới đâu}
  {"op": "text", "words": {"vi": "gợi ý", "en": "gợi ý"}}  -> {"text": câu nghe được}
Âm thanh chỉ nằm trong bộ nhớ, không ghi ra đĩa.
"""
import json
import os
import sys
import threading
from pathlib import Path

ENV = Path(__file__).resolve().parent.parent / ".voice"
for d in (ENV / "env/Lib/site-packages/nvidia").glob("*/bin"):
    os.environ["PATH"] = f"{d}{os.pathsep}{os.environ['PATH']}"
os.environ["HF_HUB_OFFLINE"] = "1"

import numpy as np

import commands

RATE = 16000
NAME_PART = 4  # giây đầu câu được nghe lại để tìm tên


def normalize(pcm):
    x = pcm.astype(np.float32) / 32768
    if len(x):
        x -= x.mean()
        x *= min(0.5 / max(float(np.abs(x).max()), 1e-4), 60)  # mic nhỏ tiếng nên kéo lên, tối đa 60 lần
    return x


def speech_tail(pcm):
    """(có tiếng người không, đã im bao nhiêu giây kể từ tiếng cuối)"""
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    if len(pcm) < RATE // 4:
        return False, 0.0
    found = get_speech_timestamps(normalize(pcm), VadOptions(min_silence_duration_ms=300, speech_pad_ms=0))
    return (True, (len(pcm) - found[-1]["end"]) / RATE) if found else (False, 0.0)


def language(model, pcm):
    """Cậu chỉ nói tiếng Việt hoặc tiếng Anh, nên chỉ so hai tiếng này."""
    score = dict(model.detect_language(normalize(pcm), vad_filter=True)[2])
    return "en" if score.get("en", 0) > score.get("vi", 0) else "vi"


def transcribe(model, pcm, words=None):
    lang = language(model, pcm)
    parts, _ = model.transcribe(normalize(pcm), language=lang, beam_size=5, condition_on_previous_text=False,
                                vad_filter=True, hotwords=(words or {}).get(lang))  # không lọc im lặng thì Whisper bịa chữ
    return " ".join(p.text.strip() for p in parts)


def spoken_seconds(pcm):
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    found = get_speech_timestamps(normalize(pcm), VadOptions(min_silence_duration_ms=300))
    return (found[-1]["end"] - found[0]["start"]) / RATE if found else 0


def score_commands(model, pcm, named=False):
    """Tiếng nói này khớp từng câu lệnh tới đâu: [(tổng điểm, điểm trung bình, nghĩa)]. named: câu có gọi "Mavis" ở đầu, phần tên không tính điểm."""
    from faster_whisper.audio import pad_or_trim
    from faster_whisper.tokenizer import Tokenizer
    features = model.feature_extractor(normalize(pcm))
    frames = min(features.shape[-1], 3000)
    encoded, scores = model.encode(pad_or_trim(features)), []
    for lang, meanings in commands.PHRASES.items():
        tok = Tokenizer(model.hf_tokenizer, True, task="transcribe", language=lang)
        name = tok.encode(" Mavis,") if named else []
        for meaning, ways in meanings.items():
            for text in ways:
                ids = name + tok.encode(" " + (text.lower() if named and not text.startswith("AC") else text))
                probs = model.model.align(encoded, tok.sot_sequence, [ids], frames)[0].text_token_probs[len(name):]
                logs = np.log(np.maximum(probs, 1e-9))
                scores.append((float(logs.sum()), float(logs.mean()), meaning))
    return scores


def listen_for_name(model, pcm):
    """Nghe lại đầu câu, lần này có gợi ý tên. Gợi ý có thể làm Whisper tự bịa ra tên, nên kèm điểm khớp để bên gọi xét."""
    from faster_whisper.audio import pad_or_trim
    from faster_whisper.tokenizer import Tokenizer
    from faster_whisper.vad import VadOptions, get_speech_timestamps
    found = get_speech_timestamps(normalize(pcm), VadOptions(min_silence_duration_ms=300))
    if not found:
        return dict(ways=[], fit=-99.0)
    start = max(0, found[0]["start"] - RATE // 4)
    x, ways = normalize(pcm[start:start + NAME_PART * RATE]), []
    for lang, hint in ((language(model, pcm), "Mavis"), ("en", "Hey Mavis")):
        parts, _ = model.transcribe(x, language=lang, beam_size=5, condition_on_previous_text=False, vad_filter=True, hotwords=hint)
        ways.append(" ".join(p.text.strip() for p in parts))
    features = model.feature_extractor(x)
    encoded, fit = model.encode(pad_or_trim(features)), -99.0
    for lang in ("vi", "en"):
        tok = Tokenizer(model.hf_tokenizer, True, task="transcribe", language=lang)
        name = len(tok.encode(" Mavis"))
        for text in (" Mavis", " Hey Mavis"):
            probs = model.model.align(encoded, tok.sot_sequence, [tok.encode(text)], min(features.shape[-1], 3000))[0].text_token_probs
            fit = max(fit, float(np.log(np.maximum(probs[-name:], 1e-9)).mean()))
    return dict(ways=ways, fit=round(fit, 2))


def load_model():
    from faster_whisper import WhisperModel
    path = str(ENV / "whisper-turbo-ct2")
    try:
        model = WhisperModel(path, device="cuda", compute_type="int8_float16")
        list(model.transcribe(np.zeros(RATE, dtype=np.float32), language="vi")[0])  # lỗi thiếu thư viện GPU chỉ hiện lúc này
        return model, "card đồ họa"
    except (RuntimeError, ValueError) as e:
        print("Không dùng được card đồ họa, chuyển sang CPU:", e, file=sys.stderr, flush=True)
        return WhisperModel(path, device="cpu", compute_type="int8"), "CPU"


def main():
    out, sys.stdout = sys.stdout, sys.stderr
    loaded = {}

    def load():
        try:
            loaded["model"] = load_model()[0]
        except Exception as e:
            loaded["error"] = str(e)

    speech_tail(np.zeros(RATE, dtype="<i2"))  # mở sẵn bộ lọc tiếng người trước mô hình lớn
    loader = threading.Thread(target=load, daemon=True)
    loader.start()
    clip = b""
    for line in iter(sys.stdin.buffer.readline, b""):
        cmd = json.loads(line)
        try:
            if cmd["op"] == "audio":
                clip = (b"" if cmd["reset"] else clip) + sys.stdin.buffer.read(cmd["n"])
                speech, tail = speech_tail(np.frombuffer(clip, dtype="<i2"))
                reply = dict(speech=speech, tail=round(tail, 2))
            else:
                loader.join()
                if "error" in loaded:
                    raise RuntimeError(loaded["error"])
                pcm = np.frombuffer(clip, dtype="<i2")
                if cmd["op"] == "text":
                    reply = dict(text=transcribe(loaded["model"], pcm, cmd.get("words")))
                elif cmd["op"] == "name":
                    reply = listen_for_name(loaded["model"], pcm)
                else:
                    short = 0 < spoken_seconds(pcm) <= commands.LONGEST
                    reply = dict(text=commands.choose(score_commands(loaded["model"], pcm, cmd["named"])) if short else "")
        except Exception as e:
            reply = dict(error=str(e))
        out.write(json.dumps(dict(reply, id=cmd.get("id"))) + "\n")
        out.flush()
    os._exit(0)  # cầu nối đã đóng: thoát ngay, trả bộ nhớ card đồ họa


if __name__ == "__main__":
    main()
