"""Trí nhớ của Mavis, nằm trong .voice/memory.json trên máy: câu hỏi và trả lời trong 7 ngày, và những điều cậu dặn nhớ.
Chỉ khi cậu hỏi chuyện cũ hoặc chuyện của mình thì phần liên quan mới được gửi kèm cho Haiku."""
import json
import os
import re
import time
from datetime import datetime, timedelta
from pathlib import Path

FILE = Path(os.environ.get("MAVIS_DATA") or Path(__file__).resolve().parent.parent / ".voice") / "memory.json"
KEEP_DAYS = 7
MAX_NOTES = 40     # điều cậu dặn, giữ tới khi cậu bảo quên
MAX_SHOWN = 12     # số câu cũ gửi kèm mỗi lần hỏi lại
CONFIRM = 60       # giây để nói lại lần nữa khi bảo quên hết

NOTE = re.compile(
    r"(?:(?:please|can you|could you) )?(?:remember|keep in mind|don['’]?t forget|(?:make a )?note)(?P<that>,? (?:that|this))?[:,]? (?P<en>.+)"
    r"|(?:(?:hãy|làm ơn|nhờ bạn) )?(?:ghi nhớ|ghi lại|lưu lại|nhớ)(?P<vi_that>(?: (?:giúp|giùm|dùm|hộ|cho))?(?: (?:tôi|tui|mình))?(?: (?:là|rằng))?)[:,]? (?P<vi>.+)",
    re.I)
NOT_NOTE = re.compile(r"(what|when|who|where|how|if|why|me|the last|anything|gì|không|chuyện|hôm|lần|câu)\b", re.I)
FORGET_ALL = re.compile(r"(please )?(forget (everything|it all|all of it)|(clear|erase|wipe) (your|my|the) memory)( (please|you know))*"
                        r"|(hay )?(quen (het|tat ca)|xoa (het )?(tri nho|bo nho))( (di|moi thu|moi chuyen|tri nho))*")
FORGET = re.compile(r"(?:please )?forget (?:(?:about|that|what i (?:said|told you) about) ?)?(.*)|(?:hay )?quen (?:(?:chuyen|viec|ve|di) ?)*(.*)")
ASKED = re.compile(r"\bdid i (just )?(ask|say|tell|mention|talk)|\b(i asked|i told you|do you (still )?remember|you remember|remind me what)\b"
                   r"|^(?=.*\b(hom qua|hom truoc|hoi nay|luc nay|nay gio|tuan truoc|da|vua)\b)(?=.*\b(hoi|noi|dan)\b)(?=.*\b(toi|tui|minh)\b)"
                   r"|\b(hoi|dan|noi) (nhung )?gi\b|\b(co|con) nho\b|\bnho (nhung )?gi\b")
PAST = re.compile(r"\b(yesterday|earlier|last (time|week|night)|previously|hom qua|hom truoc|hoi nay|tuan truoc|lan truoc)\b")
MINE = re.compile(r"\b(my|mine|i|i m|we|our|toi|tui|minh)\b")
POLITE = re.compile(r"\b(cho|giup|noi|ke|bao) (toi|tui|minh)\b|\b(toi|tui|minh) (muon|can) (hoi|biet)\b|\bcan i\b")
COMMON = set("""the and for you your are was were what when who where how why did does that this with about have has had can could tell
ask asked said say yesterday today earlier remember forget sir mavis hom qua nay toi tui minh hoi noi gi ve cua cho biet nho quen
la co khong bao nhieu nhu nao the cau chuyen viec dan""".split())


class Memory:
    def __init__(self, fold):
        self.fold, self.asked_all, self.cleaned = fold, 0, 0
        self.data = dict(talk=[], notes=[])
        try:
            d = json.loads(FILE.read_text(encoding="utf-8"))
            self.data = dict(talk=list(d["talk"]), notes=list(d["notes"]))
        except FileNotFoundError:
            pass
        except (OSError, ValueError, KeyError, TypeError) as e:
            print("[trí nhớ] không đọc được, giữ lại thành .bad:", e, flush=True)
            try:
                os.replace(FILE, FILE.with_suffix(".bad"))
            except OSError:
                pass
        self.tidy()

    def save(self):
        try:
            FILE.parent.mkdir(exist_ok=True)
            part = FILE.with_suffix(".tmp")
            part.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(part, FILE)
            return True
        except OSError as e:
            print("[trí nhớ] không ghi được:", e, flush=True)
            return False

    def tidy(self):
        """Bỏ câu đã quá 7 ngày; gọi liên tục cũng được, mỗi giờ mới làm một lần."""
        now = time.time()
        if now - self.cleaned < 3600:
            return
        self.cleaned = now
        fresh = [t for t in self.data["talk"] if t["at"] > now - KEEP_DAYS * 86400]
        if len(fresh) != len(self.data["talk"]):
            self.data["talk"] = fresh
            self.save()

    def add(self, question, answer):
        self.data["talk"].append(dict(at=int(time.time()), q=question[:200], a=answer[:200]))
        self.save()

    def words(self, text):
        return {w for w in self.fold(text).split() if len(w) > 1 and w not in COMMON}

    def command(self, heard, named=True):
        """Câu trả lời nếu cậu dặn nhớ hoặc bảo quên, không thì None."""
        text, q, notes = heard.strip(" ,.!?…"), self.fold(heard), self.data["notes"]
        if FORGET_ALL.fullmatch(q):
            if time.time() - self.asked_all > CONFIRM:
                self.asked_all = time.time()
                return "Everything, sir? Say that again to confirm."
            self.asked_all, self.data = 0, dict(talk=[], notes=[])
            return "All forgotten, sir." if self.save() else "I could not erase it, sir."
        if (m := NOTE.fullmatch(text)) and not heard.rstrip().endswith("?"):
            what = m["en"] or m["vi"]
            sure = m["that"] or m["vi_that"] or named and (m["en"] or re.match(r"(hãy|làm ơn|ghi|lưu)", text, re.I))
            if re.match(r"(make a )?note", text, re.I) and not m["that"]:
                sure = False
            if sure and not NOT_NOTE.match(what) and not re.search(r"\b(không|gì|chưa|hông)$", what, re.I) and len(what.split()) > 1:
                if len(notes) >= MAX_NOTES:
                    return "My notes are full, sir. Have me forget one."
                notes.append(dict(at=int(time.time()), text=what[:200]))
                return "Noted, sir." if self.save() else "I could not write that down, sir."
        if m := FORGET.fullmatch(q):
            what = m[1] if m[1] is not None else m[2]
            if not what and not re.search(r"\b(that|di|chuyen|viec)\b", q) or what == "it":
                return None  # "forget it" nghĩa là thôi bỏ qua
            if not notes:
                return "I have no such note, sir."
            want = self.words(what)
            score = lambda n: len(want & self.words(n["text"])) / len(want)
            found = max(reversed(notes), key=score) if want else notes[-1]
            if want and score(found) < 0.5:
                return "I have no such note, sir."
            notes.remove(found)
            return "Forgotten, sir." if self.save() else "I could not erase it, sir."
        return None

    def recalls(self, heard):
        """Hỏi thẳng về chuyện đã nói với Mavis."""
        return bool(ASKED.search(self.fold(heard)))

    def context(self, heard):
        """Phần trí nhớ gửi kèm câu hỏi; rỗng nếu là câu hỏi bình thường."""
        q, now, lines = self.fold(heard), datetime.now(), []
        old = self.recalls(heard) or PAST.search(q)
        when = lambda at: f"{datetime.fromtimestamp(at):%a %b %d %H:%M}"
        if old or MINE.search(POLITE.sub("", q)):
            lines += [f"- noted {when(n['at'])}: {n['text']}" for n in self.data["notes"]]
        if old:
            talk = [t for t in self.data["talk"] if t["at"] > time.time() - KEEP_DAYS * 86400]
            back = 1 if re.search(r"\b(yesterday|last night|hom qua)\b", q) else 0 if re.search(
                r"\b(today|this (morning|afternoon)|hom nay|sang nay)\b", q) else None
            if back is not None:
                day = (now - timedelta(days=back)).date()
                talk = [t for t in talk if datetime.fromtimestamp(t["at"]).date() == day]
            want = self.words(heard)
            best = sorted(talk, key=lambda t: (len(want & self.words(t["q"] + " " + t["a"])), t["at"]))[-MAX_SHOWN:]
            lines += [f"- {when(t['at'])} user asked: {t['q']} / you said: {t['a']}" for t in sorted(best, key=lambda t: t["at"])]
            if not lines:
                lines = ["- nothing on record for that"]
        return "\n".join(lines)
