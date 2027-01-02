"""Nói chuyện với Mavis: thu từ mic của board, nhận giọng trên máy, trả lời từ dữ liệu có sẵn (0 token),
câu ngoài danh sách thì hỏi Haiku (brain.py), rồi đọc lên nếu có khóa ElevenLabs."""
import json
import queue
import re
import subprocess
import threading
import time
import unicodedata
import zlib
from datetime import datetime
from difflib import SequenceMatcher
from pathlib import Path

import apps
import brain
import butler
import climate
import eye
import knobs
import maths
import mavis
import memory
import music
import nexus
import pc
import power
import projects
import speech
import tank
import wake
from mic import Link

ROOT = Path(__file__).resolve().parent.parent
PYTHON = ROOT / ".voice/env/Scripts/python.exe"
MODEL = ROOT / ".voice/whisper-turbo-ct2/model.bin"
IDLE_LIMIT = 600   # giây không dùng thì đóng mô hình, trả bộ nhớ card đồ họa
PAUSE = 0.9        # giây im lặng sau câu nói thì coi như nói xong
NO_SPEECH = 5      # giây không nghe thấy tiếng người thì thôi
HINTS = {"vi": ["hạn mức", "phiên", "Mavis", "Claude"], "en": ["usage limit", "session", "Mavis", "Claude"]}
SUM_KEEP = 120     # giây còn nhớ kết quả phép tính vừa rồi
FOLLOW = 5         # giây sau câu trả lời mà cậu hỏi tiếp không cần gọi tên
FOLLOW_MAX = 6     # số câu hỏi tiếp liền nhau, để tiếng TV không kéo Mavis nói mãi
KEEP = {b"REFRESH", b"SNOOZE"}  # nút trên màn hình, vòng lặp chính xử lý sau câu nói
POLITE = 2         # giây chờ người đang nói dứt câu rồi mới báo xong việc; board tự "ting" sau 4 giây
TOGETHER = 120     # giây; các việc xong trong khoảng này mà chưa báo thì báo chung một câu
AC_WAIT = 15       # giây chờ Panasonic nhận lệnh máy lạnh
ANSWER_WAIT = 20   # giây chờ cậu trả lời câu hỏi lại
PART = 8000        # số mẫu mỗi đoạn tiếng gửi sang board, nửa giây


def note(*what):
    """Ghi từng bước vào mavis.log để biết vì sao Mavis im. Câu không gọi tên thì không ghi chữ nào của nó."""
    print(f"{time.strftime('%H:%M:%S')} [nghe]", *what, flush=True)


def fold(text):
    """Bỏ dấu, chữ thường, chỉ còn chữ và số."""
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return " ".join(re.sub(r"[^a-z0-9]+", " ", "".join(c for c in text if not unicodedata.combining(c))).split())


def sound(text):
    """Gộp các âm hay bị nghe lẫn: Nexus / Nê Sớt / Nesos."""
    text = fold(text).replace(" ", "")
    for a, b in (("ch", "j"), ("tr", "j"), ("ph", "f"), ("x", "s"), ("c", "k"), ("q", "k"), ("y", "i"), ("u", "o")):
        text = text.replace(a, b)
    return text


def find_session(heard, items):
    """Phiên được nhắc tên trong câu, kể cả khi tên bị nghe lệch."""
    words, best, score = fold(heard).split(), None, 0
    for s in items:
        name = fold(s["name"]).split()
        if len(name) >= 3:  # tên dài: cậu chỉ cần nói phần lớn các chữ
            r = sum(w in words for w in name) / len(name)
            r = r if r >= 0.5 else 0
        else:
            target, r = sound(s["name"]), 0
            for n in range(1, 5):
                for i in range(len(words) - n + 1):
                    r = max(r, SequenceMatcher(None, target, sound(" ".join(words[i:i + n]))).ratio())
            r = r if r >= 0.75 else 0
        if r > score:
            best, score = s, r
    return best


# Câu hỏi ngày giờ chỉ gồm các chữ này. Có chữ lạ ("ở Tokyo", "họp") là hỏi chuyện khác, không đoán bừa.
CLOCK_WORDS = set("""what which s is it the time date day today tomorrow yesterday now right current currently please can could
you tell me do know have and of month year hey mavis marvis was will be
bay gio hien tai la may roi hom nay qua ngay mai thu bao nhieu thang nam gi vay nhi a cho toi tui minh biet xem di oi voi va""".split())


def ask_clock(q):
    """Hỏi ngày giờ thì trả về (hỏi giờ, hỏi ngày, lệch mấy ngày), không thì None."""
    if not set(q.split()) <= CLOCK_WORDS:
        return None
    days = 1 if re.search(r"\b(tomorrow|ngay mai|mai)\b", q) else -1 if re.search(r"\b(yesterday|hom qua)\b", q) else 0
    hour = bool(re.search(r"\btime\b|\b(may|bao nhieu|ngay) gio\b|\bgio hien tai\b", q)) and not days
    date = bool(re.search(r"\b(date|day|month|year)\b|\bthu may\b|\b(ngay|thang|nam) (may|gi|bao nhieu|gio|thang)\b", q))
    return (hour, date, days) if hour or date else None


def answer(heard, items, usage):
    """(hiểu được không, chữ hiện trên màn hình, chữ đem đọc)"""
    q = re.sub(r"^((hey|hi|hello|ok|okay) (mavis|marvis|jarvis)\b|(mavis|marvis|jarvis) (?=what|how|which|when|is|are|any|do)) ?", "",
               fold(heard))
    if not q:
        return False, *butler.SILENCE
    if re.search(r"\b(han|hang|hanh|hen|hanh) muc\b|\busage\b|\bgioi han\b|\blam moi\b|\bdu dung\b|\bphan tram\b(?! cua \d)"
                 r"|\bkhung (5|nam)\b"
                 r"|\b(limits?|quota|allowance)\b|\bhow much\b.*\b(left|remain\w*)\b|\bwhen\b.*\bresets?\b", q):
        return True, *butler.usage(q, usage)
    if when := ask_clock(q):
        return True, *butler.clock(*when)
    asks = re.search(r"\b(dang|lam gi|sao roi|the nao|toi dau|den dau|xong chua|bao lau|tien do|ra sao"
                     r"|doing|status|progress|working on|going|how far|how long|how s|how is|what s|what is|done|finished)\b", q)
    if asks and (s := find_session(q, items)):
        return True, *butler.session(s)
    # "chờ tôi" phải còn dấu: bỏ dấu thì "giúp gì cho tôi" cũng thành "cho toi"
    if re.search(r"\bcan (tui|toi|minh|duyet)\b|\bcho ((tui|toi|minh) )?duyet\b"
                 r"|(?<!\bi )\b(needs?|requires?|wants?|waiting (for|on)) (me|my)\b|\bneeds? (approval|attention)\b", q) \
            or re.search(r"\bchờ (tui|tôi|mình)\b", unicodedata.normalize("NFC", heard.lower())):
        return True, *butler.sessions(items, True)
    if re.search(r"\bphien\b|\bclaude\b.*\blam\b", q) and (asks or re.search(r"\b(may|bao nhieu|nao)\b", q)) \
            or re.search(r"\bsessions?\b", q) and re.search(r"\b(how many|which|what|any|running|active|list)\b", q) \
            or re.search(r"\b(what s|what is|anything|who s) (still |currently )?(running|going on|happening)\b", q):
        return True, *butler.sessions(items, False)
    return False, *butler.refuse()


def ends_talk(heard):
    """"Cảm ơn", "thôi được rồi": cậu nói xong rồi, không phải câu hỏi tiếp."""
    return bool(re.fullmatch(
        r"((ok|okay|oke|no|great|good|nice|all right|alright|well|duoc roi|thoi|vay|roi) )*"
        r"(thanks?( you)?|thank you|cam on|that s (all|it)|never mind|khong can( nua)?|duoc roi|thoi( khoi)?|good( night)?)"
        r"( (you|so much|very much|a lot|mavis|sir|cau|ban|nhe|nha|nhieu|cac ban|nothing|then|for now))*", fold(heard)))


class Worker:
    def __init__(self):
        self.proc, self.used, self.replies, self.last = None, 0, queue.Queue(), 0

    def start(self):
        self.used = time.time()
        if self.proc and self.proc.poll() is None:
            return
        self.replies = replies = queue.Queue()
        with open(ROOT / "bridge/voice.log", "w", encoding="utf-8") as log:
            self.proc = proc = subprocess.Popen(
                [str(PYTHON), "-X", "utf8", str(ROOT / "bridge/voice_worker.py")], stdin=subprocess.PIPE,
                stdout=subprocess.PIPE, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

        def read():
            for line in proc.stdout:
                replies.put(json.loads(line))
            replies.put(dict(error="bộ nhận giọng đã dừng", id=None))
        threading.Thread(target=read, daemon=True).start()

    def send(self, data=b"", **cmd):
        self.last += 1
        try:
            self.proc.stdin.write(json.dumps(dict(cmd, id=self.last)).encode() + b"\n" + data)
            self.proc.stdin.flush()
        except OSError as e:
            raise RuntimeError("bộ nhận giọng đã dừng") from e

    def stop(self):
        if self.proc:
            self.proc.kill()
            self.proc.wait()
            self.proc = None

    def reap(self):
        if self.proc and time.time() - self.used > IDLE_LIMIT:
            self.stop()


class Voice:
    def __init__(self):
        self.worker, self.link, self.events = Worker(), None, set()
        self.sum, self.sum_at = None, 0  # kết quả phép tính vừa rồi, để hỏi tiếp "chia cho 3"
        self.offered = False  # câu trả lời vừa rồi là câu hỏi, nên một chữ "có" cũng là lời đáp
        self.ear, self.quiet_at, self.brain = wake.Ear(self.worker), 0, brain.Brain()
        self.follow, self.extra = 0, 0  # hỏi tiếp được tới lúc nào, đã hỏi tiếp mấy câu
        self.memory = memory.Memory(fold)
        self.nexus = nexus.Nexus()
        self.asking = None  # đang hỏi lại "tăng hay giảm": (của Mavis hay không, cái cần chỉnh, chờ tới lúc nào)
        self.asking_ac = 0  # đang hỏi lại về máy lạnh, chờ tới lúc nào
        self.player = music.Player()
        self.asking_song = 0  # đang hỏi lại muốn nghe bài nào, chờ tới lúc nào
        self.asking_project = None  # đang hỏi lại mở dự án nào: (đã rõ một dự án chưa, các dự án, chờ tới lúc nào)
        self.asking_sleep = 0  # đang hỏi lại có cho máy ngủ không, chờ tới lúc nào
        self.looked = False  # Haiku đang giữ ảnh màn hình của câu vừa rồi
        self.done, self.asked, self.said = [], 0, ""  # việc xong chưa báo (lúc xong, số giây đã chạy), board xin báo lúc nào, câu báo gần nhất
        self.shown = 0  # màn hình đang báo gì về câu hỏi tiếp, xem show_next

    def attach(self, board):
        """Dùng một Link cho cả lần cắm cáp, để không rơi dòng nào giữa hai lần đọc."""
        if not self.link or self.link.board is not board:
            self.events = set()
            self.link, self.shown = Link(board, self.events.add), 0
            self.ear.rest()

    def overhear(self, board, tick, current):
        """Gọi liên tục lúc rảnh: nghe thấy tên thì trả lời, hoặc mở mic nghe câu hỏi."""
        if not PYTHON.exists() or not MODEL.exists():
            return
        heard = self.ear.poll(self.link)
        rest = wake.called(heard, fold, sound) if heard else None
        if self.events & {b"HUSH", b"VOICE CANCEL"}:  # cậu chạm để đóng câu trả lời
            self.follow = self.quiet_at = 0
        self.free_music()
        if not heard:
            return self.show_next(board)
        if rest is None:
            if (self.ear.heard_at or time.time()) < self.follow:
                note("câu nói tiếp, không gọi tên")
                self.follow_up(board, tick, heard, current)
                return
            rest = self.name_again(tick)
            if rest is None:
                return note("có người nói, không nghe ra tên")
        note("được gọi tên", "kèm câu hỏi" if rest else "")
        self.extra = 0
        self.player.hold()
        try:
            if not self.call(board, 1):
                note("board đang bận, bỏ câu này")
                return
            self.events &= KEEP
            self.warm()
            if not rest:
                return self.greet(board, tick)
            again = self.hear_again(tick, current)
            if again is None:
                return
            rest = wake.called(again, fold, sound) or rest
            result = self.consider(tick, rest, current, ("Mavis " + rest,))
            if result:
                self.reply(board, tick, rest, result)
        except TimeoutError as e:
            print("[gọi tên]", e, flush=True)
        finally:
            self.ear.rest()

    def name_again(self, tick):
        """Lần đầu không ra tên thì nghe lại với gợi ý tên. Trả về như wake.called()."""
        self.events -= {b"HUSH", b"VOICE CANCEL"}
        try:
            self.worker.send(op="name")
            r = self.wait_reply(tick, time.time() + 10)
            if not r:
                return None
            rest = wake.called_softly(r["ways"], r["fit"], fold, sound)
            named = wake.called_softly(r["ways"], 0, fold, sound) is not None
            note("nghe lại:", "nhận" if rest is not None else "ra tên nhưng tiếng không đủ giống" if named else "không ra tên", "- điểm", r["fit"])
            return rest
        except (RuntimeError, TimeoutError) as e:
            print("[gọi tên]", e, flush=True)
            return None

    def free_music(self):
        """Nói chuyện xong thì trả nhạc lại, hoặc mở bài vừa nhờ. Chờ đọc hết câu, và chờ hết lượt hỏi tiếp nếu không nhờ gì về nhạc."""
        now = time.time()
        if not self.player.holding or self.again or now < self.quiet_at:
            return
        if self.player.then:
            self.follow = 0  # lời bài hát không được thành câu hỏi tiếp
        elif now < self.follow or self.shown:
            return
        self.player.release()

    def show_next(self, board):
        """Cậu vừa cất tiếng hỏi tiếp thì màn hình hiện ngay "Đang nghe cậu" (1), nói xong thì "Đang hiểu" (2), không thì thôi (0)."""
        ear = self.ear
        step = 0 if ear.skip or not ear.began or ear.began >= self.follow else 2 if ear.waiting and ear.waiting[0] == "text" else 1
        if step != self.shown:
            board.write(b"NEXT\t%d\n" % step)
            self.shown = step

    def hear_again(self, tick, current):
        """Nhận lại câu vừa rồi, lần này có gợi ý tên phiên. None nếu cậu hủy, "" nếu lỗi."""
        try:
            self.worker.send(op="text", words=self.hints(current))
            r = self.wait_reply(tick, time.time() + 20)
            return r and r["text"]
        except (RuntimeError, TimeoutError) as e:
            print("[gọi tên]", e, flush=True)  # vẫn còn câu nghe lần đầu
            return ""

    def follow_up(self, board, tick, heard, current):
        """Câu nói ngay sau câu trả lời, không gọi tên. Không chắc là nói với Mavis thì im lặng bỏ qua, màn hình giữ nguyên."""
        if len(heard.split()) < 2 and not self.offered and not self.asking and not self.asking_ac and not self.asking_song and not self.asking_sleep and not self.asking_project and not knobs.understand(heard, fold):  # "ừ", tiếng động: vẫn chờ câu hỏi tiếp
            return
        self.follow = 0
        if ends_talk(heard):
            self.asking_project = None
            return
        self.events &= KEEP
        try:
            heard = self.hear_again(tick, current) or heard
            result = self.consider(tick, heard, current, named=False)
            if result and result[0] and self.call(board, 1):
                self.extra += 1
                self.reply(board, tick, heard, result)
        except TimeoutError as e:
            print("[hỏi tiếp]", e, flush=True)
        finally:
            self.ear.rest()

    def call(self, board, ready):
        """Báo board có người gọi. 1: chờ câu trả lời; 0: mở mic nghe câu hỏi, board báo lại VOICE START."""
        board.write(b"CALL\t%d\n" % ready)
        return self.link.wait(b"CALL ", 2) == b"CALL OK"

    def greet(self, board, tick):
        """Chỉ gọi tên: hỏi cậu cần gì, đọc xong thì mở mic. Tắt giọng đọc thì mở mic luôn."""
        text = butler.greet(time.localtime().tm_hour)
        self.quiet_at = 0
        self.reply(board, tick, "Mavis", (True, text, text))
        self.follow = 0  # sắp mở mic hỏi thẳng
        while time.time() < self.quiet_at and not self.events & {b"HUSH", b"VOICE START"}:
            tick()
            self.link.lines()
            time.sleep(0.02)
        if self.events & {b"HUSH", b"VOICE START"}:  # cậu chạm để đóng thì thôi
            return note("cậu đã chạm màn hình, không mở mic nữa")
        for _ in range(3):
            if self.call(board, 0):
                return note("mở mic nghe lệnh")
            time.sleep(0.2)
        note("board không mở được mic")

    def warm(self):
        """Mở sẵn Haiku trong lúc cậu còn đang nói. Gọi tên lại là chuyện mới, nên bỏ ảnh màn hình cũ."""
        if self.looked:
            self.looked = False
            self.brain.stop()
        try:
            self.brain.start()
        except (RuntimeError, OSError) as e:
            print("[haiku]", e, flush=True)

    def consider(self, tick, heard, current, also=(), named=True):
        """Dặn nhớ hay bảo quên -> câu Mavis tự trả lời được -> hỏi Haiku. also: cách hiểu khác của cùng câu nói."""
        plain = wake.called(heard, fold, sound) or heard
        if done := self.project((plain, *also)):
            return done
        if said := self.memory.command(plain, named):
            if "orgotten" in said:
                self.brain.stop()  # Haiku đang mở cũng phải quên
            return True, said, said
        if not self.asking and (sum_ := maths.understand(plain, self.sum if time.time() - self.sum_at < SUM_KEEP else None)):
            done = self.calculate(sum_, plain)
            self.memory.add(plain, done[1])
            return done
        ways = heard, *also
        if not self.makes_sense(ways, current) and (command := self.match_command(tick, bool(also))):
            ways = command,
        if done := self.switch(ways):
            return done
        if op := next((op for h in ways if (op := tank.understand(h, fold))), None):
            return self.aquarium(op)
        if app := next((a for h in ways if (a := apps.understand(h, fold))), None):
            return self.launch(app)
        if (done := self.tune(tick, ways, current()[1])) != ():
            return done
        if done := self.cool(tick, ways):
            return done
        if done := self.turn_knob(ways):
            return done
        if named and (everything := next((e for h in ways if (e := eye.understand(h, fold)) is not None), None)) is not None:
            return self.look(tick, plain, everything, current()[1])
        if done := self.schedule(tick, plain):
            self.memory.add(plain, done[1])
            return done
        answers = [answer(h, *current()) for h in (heard, *also)]
        result = None if self.memory.recalls(plain) else next((a for a in answers if a[0]), None)
        result = result or self.think(tick, heard, current()[1], answers[0], named)
        if result and result[0] and not self.looked:  # chuyện trên màn hình thì không lưu lại
            self.memory.add(plain, result[1])
        return result

    def calculate(self, sum_, question):
        ok, shown, spoken, result = maths.reply(sum_, question)
        if result:
            self.sum, self.sum_at = result, time.time()
        return ok, shown, spoken

    def makes_sense(self, ways, current):
        """Đã hiểu là một lệnh hoặc một câu hỏi Mavis tự trả lời được, khỏi cần so tiếng."""
        if self.asking or max(self.asking_ac, self.asking_song, self.asking_sleep) > time.time():  # đang chờ "tắt", "30", tên bài
            return True
        return any(eye.understand(h, fold) is not None or music.understand(h, fold) or power.understand(h, fold) or tank.understand(h, fold) or apps.understand(h, fold) or climate.understand(h, fold) or knobs.understand(h, fold) or nexus.ask(fold(h), [], datetime.now())
                   or answer(h, *current())[0] for h in ways)

    def match_command(self, tick, named):
        """So thẳng tiếng vừa nghe với các lệnh ngắn (commands.py), vì Whisper hay viết sai câu ngắn. "" nếu không khớp."""
        if not self.worker.proc:
            return ""
        try:
            self.worker.send(op="command", named=named)
            r = self.wait_reply(tick, time.time() + 5)
            note("chữ không ra lệnh nào, so tiếng thì ra:", (r and r["text"]) or "không khớp")
            return r["text"] if r else ""
        except (RuntimeError, TimeoutError) as e:
            print("[so lệnh]", e, flush=True)
            return ""

    def look(self, tick, question, everything, usage):
        """Chụp màn hình rồi hỏi Haiku. Màn hình nhỏ báo trước khi gửi, cậu chạm vào thì thôi. Chỉ gọi khi câu nói có gọi tên."""
        if power.curtain and power.curtain.poll() is None:
            return False, *butler.same("The screens are off, sir.")
        if not brain.allowed(usage):
            return False, *butler.same("I am saving your limit, sir, so I cannot look.")
        try:
            shots = eye.look(everything)
        except (OSError, ImportError) as e:
            print("[màn hình]", e, flush=True)
            return False, *butler.same("I cannot see your screen, sir.")
        board = self.link.board
        self.events -= {b"HUSH"}
        board.write(mavis.encode("V", 1, mavis.clean(question, 60), "Looking at your screen, sir." if mavis.english.on else "Đang xem màn hình...").encode("utf-8"))
        end = time.time() + 0.8
        while time.time() < end:
            if self.cancelled(tick) or b"HUSH" in self.events:
                note("cậu đã đóng, không gửi ảnh")
                return None
            time.sleep(0.02)
        if not self.call(board, 1):
            return None
        note("xem màn hình:", len(shots), "ảnh,", sum(map(len, shots)) // 1024, "KB")
        try:
            self.looked = True
            text = self.brain.ask(question, lambda: self.cancelled(tick), True, images=shots)
        except (RuntimeError, TimeoutError, OSError) as e:
            print("[haiku]", e, flush=True)
            return False, *butler.UNREACHABLE
        if text is None:
            return None
        if text.strip(" .") in ("", "LOOK"):  # chẳng hạn hỏi mật khẩu đang hiện
            return False, *butler.same("I would rather not say, sir.")
        return True, brain.tidy(text), text

    def switch(self, ways):
        """Lệnh tắt, mở màn hình máy tính và cho máy ngủ. None nếu là chuyện khác."""
        asking, self.asking_sleep = self.asking_sleep > time.time(), 0
        op = next((op for h in ways if (op := power.understand(h, fold))), None)
        if asking and (op == "sleep" or any(power.agreed(h, fold) for h in ways)):
            note("cho máy ngủ")
            self.player.then, self.player.holding = lambda ids: power.sleep(), True  # đọc xong mới ngủ
            return True, *butler.same("Good night, sir.")
        return self.screen(op) if op else None

    def screen(self, op):
        note("màn hình, máy:", op)
        if op == "sleep":
            self.asking_sleep = time.time() + ANSWER_WAIT
            return True, *butler.same("Put the computer to sleep, sir?")
        if op == "on":
            power.screens_on()
            return True, *butler.same("Screens on, sir.")

        def then(ids):
            if ids:
                music.control("resume", ids)
            power.screens_off()
        self.player.then, self.player.holding = then, True
        return True, *butler.same("Screens off, sir.")

    def aquarium(self, op):
        """Hồ cá trên màn hình của Mavis."""
        note("hồ cá:", op)
        try:
            self.link.request(b"TANK\t%d\n" % dict(out=0, feed=2).get(op, 1), b"TANK ")
        except TimeoutError:
            return False, *butler.same("My display did not respond, sir.")
        return True, *butler.same(dict(out="Back to work, sir.", feed="Dinner is served, sir.").get(op, "The aquarium, sir."))

    def project(self, ways):
        """Mở dự án bằng VS Code, luôn hỏi lại trước. None nếu là chuyện khác; khi đó câu đang hỏi dở cũng bỏ, không mở gì."""
        waiting, self.asking_project = self.asking_project, None
        if waiting and waiting[2] > time.time():
            sure, among, _ = waiting
            no = next((rest for h in ways if (rest := projects.refused(h, fold)) is not None), None)
            if sure and no is None and any(power.agreed(h, fold) for h in ways):
                return self.open_project(among[0])
            names = ways if no is None else [no]
            if found := next((f for n in names if (f := projects.match(n, among if not sure else projects.folders(), fold, sound, 0.85 if sure else projects.SAME))), None):
                return self.confirm_project(found)
            if no is not None:
                return True, *butler.same("Very well, sir.")
        asked = [a for h in ways if (a := projects.understand(h, fold))]
        for name, clear in asked:
            if found := projects.match(name, projects.folders(), fold, sound, projects.SAME if clear else 0.9):
                return self.confirm_project(found)
        if any(clear for _, clear in asked):
            return self.confirm_project([], any(name for name, _ in asked))
        return None

    def confirm_project(self, found, named=True):
        everything = projects.folders()
        if not everything:
            return False, *butler.same("I have no project folders yet, sir.")
        if not found and named:
            return False, *butler.same("I found no such project, sir.")
        self.asking_sleep = 0  # chữ "có" sắp tới chỉ được trả lời một câu hỏi
        found = found[:3]
        self.asking_project = len(found) == 1, found or everything, time.time() + ANSWER_WAIT
        note("hỏi lại dự án:", ", ".join(p.name for p in found) or "chưa rõ")
        if not found:
            return True, *butler.same("Which project, sir?")
        if len(found) > 1:
            return True, *butler.same(", ".join(p.name for p in found[:-1]) + f" or {found[-1].name}, sir?")
        text = f"Open {re.sub('[-_]+', ' ', found[0].name)} in VS Code, sir?"
        return True, f"{text} {found[0].parent.name}\\{found[0].name}", text

    @staticmethod
    def open_project(path):
        name = re.sub("[-_]+", " ", path.name)
        note("mở dự án:", path.name)
        try:
            done = projects.open_in_code(path)
        except OSError as e:
            print("[dự án]", e, flush=True)
            done = False
        return done, *butler.same(f"Opening {name}, sir." if done else f"I could not open {name}, sir.")

    @staticmethod
    def launch(app):
        """Mở một app trên máy tính, hoặc đưa lên trước nếu đang mở."""
        note("mở app:", app)
        try:
            got = apps.start(app)
        except OSError as e:
            print("[app]", e, flush=True)
            return False, *butler.same(f"I could not open {app}, sir.")
        return bool(got), *butler.same({"new": f"Opening {app}, sir.", "front": f"{app} is in front of you, sir."}.get(got, f"{app} is not installed, sir."))

    def tune(self, tick, ways, usage):
        """Lệnh về nhạc và YouTube. () nếu là chuyện khác, None nếu cậu hủy."""
        asking, self.asking_song = self.asking_song > time.time(), 0
        found = next((c for h in ways if (c := music.understand(h, fold))), None)
        if not found and asking:
            found = "play", ways[-1].strip(" ,.!?…")
        if not found:
            return ()
        op, name = found
        if op == "play" and name and brain.allowed(usage):  # tên bài hay bị nghe sai: nhờ Haiku sửa, không được thì dùng chữ nghe được
            try:
                fixed = self.brain.ask(f"Play {name}" if asking else ways[-1], lambda: self.cancelled(tick), True)
                if fixed is None:
                    return None
                fixed = music.order(fixed)
                name = fixed[1] if fixed and fixed[0] == "play" else name
            except (RuntimeError, TimeoutError, OSError) as e:
                print("[haiku]", e, flush=True)
        return self.play(tick, op, name)

    def play(self, tick, op, name=""):
        """Hẹn việc về nhạc để làm khi Mavis đọc xong, cho khỏi lẫn tiếng."""
        player = self.player
        try:
            if op == "open":
                def then(ids):
                    if ids:
                        music.control("resume", ids)
                    music.show()
                said = "Opening YouTube, sir."
            elif op == "play" and name:
                found = self.aside(tick, lambda: music.search(name), 10)
                if not found:
                    return False, *butler.same("I could not find that song, sir.")
                url, title = found
                then, said = lambda ids: music.show(url, title), f"Playing {music.short(title)}, sir."
            else:
                if not player.held and not self.aside(tick, lambda: player.held or music.control("look"), 10):
                    if op != "play":
                        return False, *butler.same("Nothing is playing, sir.")
                    self.asking_song = time.time() + ANSWER_WAIT
                    return True, *butler.same("Which song, sir?")
                if op == "pause":
                    self.aside(tick, lambda: player.held or music.control("pause"), 10)
                    player.keep_quiet()
                    return True, *butler.same("Paused, sir.")
                action = "resume" if op == "play" else op
                then = lambda ids: music.control(action, ids)
                said = {"next": "Next one, sir.", "previous": "Going back one, sir.", "resume": "Carrying on, sir."}[action]
        except (OSError, TimeoutError, subprocess.SubprocessError) as e:
            print("[nhạc]", e, flush=True)
            return False, *butler.same("I could not reach YouTube, sir." if op == "play" and name else "I cannot control the player, sir.")
        player.then, player.holding = then, True
        note("nhạc:", op)
        return True, *butler.same(said)

    def aside(self, tick, work, limit):
        """Làm một việc chậm ở luồng của trình phát, trong lúc đó màn hình vẫn cập nhật."""
        done = queue.Queue()

        def job():
            try:
                done.put((True, work()))
            except Exception as e:
                done.put((False, e))
        self.player.jobs.put(job)
        end = time.time() + limit
        while done.empty():
            if time.time() > end:
                raise TimeoutError("việc về nhạc quá lâu")
            tick()
            self.link.lines()
            time.sleep(0.02)
        ok, value = done.get()
        if not ok:
            raise value
        return value

    def cancelled(self, tick):
        tick()
        self.link.lines()
        return bool(self.events & {b"VOICE CANCEL", b"VOICE START"})

    def cool(self, tick, ways):
        """Lệnh máy lạnh. Các cách hiểu không khớp nhau, hoặc chưa rõ, thì hỏi lại chứ không đoán. None nếu là chuyện khác."""
        asking, self.asking_ac = self.asking_ac > time.time(), 0
        found = {c for h in ways if (c := climate.understand(h, fold) or asking and climate.understand("ac " + h, fold))}
        if not found and not any(climate.unclear(h, fold) for h in ways):
            return None
        if not climate.connected():
            return False, *butler.same("I am not connected to your air conditioner, sir.")
        if len(found) != 1:
            self.asking_ac = time.time() + ANSWER_WAIT
            return True, *butler.same("Air conditioner on, off, or a temperature, sir?")
        done = queue.Queue()

        def work(command=found.pop()):
            try:
                done.put((True, climate.obey(*command)))
            except Exception as e:
                done.put((False, "Panasonic wants you to sign in again, sir." if isinstance(e, climate.NeedLogin)
                          else "Panasonic did not accept that, sir."))
                print("[máy lạnh]", climate.explain(e), flush=True)  # in sau, để lỗi in không làm mất câu trả lời
        threading.Thread(target=work, daemon=True).start()
        end = time.time() + AC_WAIT
        while done.empty():
            if time.time() > end:  # lệnh có thể vẫn tới nơi, nên không nói là chưa làm
                return False, *butler.same("No word from Panasonic, sir. Do check the air conditioner.")
            tick()
            self.link.lines()
            time.sleep(0.02)
        ok, text = done.get()
        note("máy lạnh:", text)
        return ok, *butler.same(text)

    def turn_knob(self, ways):
        """Lệnh âm lượng, độ sáng. ways: các cách hiểu cùng một câu. Nghe chưa rõ thì hỏi lại. None nếu là chuyện khác."""
        asking, self.asking = self.asking, None
        for h in ways:
            if knob := knobs.understand(h, fold):
                return self.adjust(*knob)
        if asking and time.time() < asking[2]:  # "up", "50", "tăng" sau câu hỏi lại
            for h in ways:
                if knob := knobs.understand(f"{asking[1]} {h}", fold):
                    return self.adjust(asking[0], *knob[1:])
        for h in ways:
            if found := knobs.unclear(h, fold):
                self.asking = *found, time.time() + ANSWER_WAIT
                return True, *butler.same(f"{found[1].capitalize()} up, down, or a number, sir?")
        return None

    def adjust(self, mine, what, op, n):
        """Chỉnh âm lượng hoặc độ sáng, của board (mine) hoặc của máy tính. Trả lời theo mức thật sau khi chỉnh."""
        def new(now, loud=0):
            return 0 if op == "mute" else (now or loud) if op == "unmute" else now if op == "ask" else knobs.target(what, op, n, now)
        try:
            before, after = (self.board_level if mine else self.pc_level)(what, new)
        except (OSError, subprocess.SubprocessError) as e:
            if mine:
                raise
            print("[máy tính]", e, flush=True)
            before = after = []
        if not after:
            return False, *butler.same(f"I cannot change your computer's {what}, sir.")
        shown, spoken = knobs.said(mine, what, before, after)
        if op == "ask":
            shown, spoken = shown.replace(" already", ""), spoken.replace(" already", "")
        return True, shown, spoken

    def board_level(self, what, new):
        """Gửi mức cuối cùng chứ không gửi "thêm 20", nên gửi lặp cũng không sao."""
        def ask(volume=-1, bright=-1):
            got = self.link.request(b"SET\t%d\t%d\n" % (volume, bright), b"SET ").split()
            return int(got[1 if what == knobs.VOLUME else 2]), int(got[3])
        now, loud = ask()
        want = new(now, loud)
        return [now], [now if want == now else ask(**{"volume" if what == knobs.VOLUME else "bright": want})[0]]

    @staticmethod
    def pc_level(what, new):
        if what == knobs.SCREEN:
            before = []
            after = pc.screens(lambda now: before.append(now) or new(now))
            return before, after
        with pc.Speaker() as s:
            level, muted = s.get()
            now = 0 if muted else level
            want = new(now, level or knobs.STEP)
            if want != now:
                s.show(want)
            level, muted = s.get()
            return [now], [0 if muted else level]

    def schedule(self, tick, question):
        """Câu hỏi lịch đơn giản thì tự trả lời theo Nexus, không thì None."""
        q = fold(question)
        if self.memory.recalls(question) or not nexus.ask(q, [], datetime.now()):
            return None
        if not self.nexus.connected:
            return False, *butler.NO_NEXUS
        self.nexus.fresh(lambda: (tick(), self.link.lines()))
        return True, *nexus.ask(q, self.nexus.tasks, datetime.now())

    def remind(self, board, tick, tasks):
        """Tới giờ một việc: board kêu, hiện tên việc, rồi đọc."""
        now, one = datetime.now(), tasks[0]
        silent = nexus.quiet(now, self.nexus.settings)
        at = int(nexus.when(one).timestamp()) if len(tasks) == 1 and one["time"] else 0
        title = "" if at else nexus.heading(tasks, now, mavis.english.on)
        self.events -= {b"HUSH", b"SOUND", b"MUTED"}
        board.write(mavis.encode("R", at, int(silent), title, mavis.clean("; ".join(map(nexus.title_of, tasks)), 110),
                                 int(self.nexus.can_snooze)).encode("utf-8"))
        if silent:
            return
        try:
            end = time.time() + 1.2  # chuông kêu xong mới đọc
            while time.time() < end:
                tick()
                self.link.lines()
                time.sleep(0.02)
            if not self.events & {b"HUSH", b"SNOOZE", b"VOICE START"}:
                self.speak(board, tick, nexus.spoken_reminder(tasks, now))
        except (RuntimeError, TimeoutError) as e:
            print("[nhắc lịch]", e, flush=True)
        self.ear.rest()

    def think(self, tick, question, usage, refusal, named=True):
        """Câu Mavis không tự trả lời được thì hỏi Haiku. None nếu cậu hủy."""
        if len(question.split()) < 2 and (named or not self.offered):  # một chữ lẻ thường là nghe nhầm tiếng động
            return refusal
        if not brain.allowed(usage):
            at = datetime.fromtimestamp(brain.back_at(usage))
            day = "" if at.date() == datetime.now().date() else f" on {at:%A}"
            return False, *butler.saving(nexus.spoken_time(at) + day)

        def cancelled():
            return self.cancelled(tick)
        try:
            records = self.memory.context(question)
            if self.sum and time.time() - self.sum_at < SUM_KEEP:
                records += f"\n- the calculation just before this gave {self.sum}"
            if self.nexus.connected and nexus.about(fold(question)):
                self.nexus.fresh(cancelled)
                records += "\nSCHEDULE\n" + nexus.records(self.nexus.tasks, datetime.now())
            text = self.brain.ask(question, cancelled, named, records)
        except (RuntimeError, TimeoutError, OSError) as e:
            print("[haiku]", e, flush=True)
            return False, *butler.UNREACHABLE
        if (text or "").strip(" .") == "LOOK":
            return self.look(tick, question, False, usage) if named else None  # không gọi tên thì không chụp
        if sum_ := maths.order(text or ""):
            return self.calculate(sum_, question)
        if knob := knobs.order(text or ""):
            return self.adjust(*knob)
        if op := power.order(text or ""):
            return self.screen(op)
        if op := tank.order(text or ""):
            return self.aquarium(op)
        if name := projects.order(text or ""):
            return self.confirm_project(projects.match(name, projects.folders(), fold, sound))
        if app := apps.order(text or ""):
            return self.launch(app)
        if order := music.order(text or ""):
            return self.play(tick, *order)
        return (True, brain.tidy(text), text) if text else None

    def hello(self, board, tick, back):
        """Laptop vừa bật: chào một câu. False nếu board đang bận, gọi lại sau."""
        text = butler.hello(time.localtime().tm_hour, back)
        try:
            if not self.call(board, 1):
                return False
            note("laptop vừa", "thức dậy," if back else "bật,", "chào cậu")
            self.reply(board, tick, "", (True, text, text), speech.LINES)
        except TimeoutError as e:
            print("[chào]", e, flush=True)
            return False
        self.ear.rest()
        return True

    def reply(self, board, tick, heard, result, folder=None):
        """Hiện chữ rồi đọc."""
        ok, text, spoken = result
        self.quiet_at, self.offered = 0, spoken.endswith("?")
        board.write(mavis.encode("V", int(ok), mavis.clean(heard, 60), mavis.clean(text, 150)).encode("utf-8"))
        try:
            self.speak(board, tick, spoken, folder)
        except (RuntimeError, TimeoutError) as e:  # chữ đã hiện, thiếu tiếng cũng không sao
            print("[đọc]", e, flush=True)
        self.follow = max(time.time(), self.quiet_at) + FOLLOW if ok and self.extra < FOLLOW_MAX else 0
        return heard, text

    @staticmethod
    def hints(current):
        names = [s["name"][:30] for s in current()[0][:8]]
        return {lang: ", ".join(dict.fromkeys(names + more)) for lang, more in HINTS.items()}

    def converse(self, board, tick, current, timeout=40):
        """Từ lúc board báo VOICE START tới lúc gửi câu trả lời. tick() giữ màn hình cập nhật; current() -> (items, usage)."""
        self.attach(board)
        self.events &= KEEP
        self.extra = 0
        self.player.hold()
        self.warm()
        try:
            heard = self.listen(board, tick, self.hints(current), time.time() + timeout)
            if heard is None:
                return note("cậu đã đóng trước khi nói xong")
            note(f"nghe được {len(heard.split())} chữ")
            result = self.consider(tick, heard, current) if heard else (False, *butler.SILENCE)
        except (RuntimeError, TimeoutError) as e:
            print("[giọng nói]", e, flush=True)
            self.worker.stop()
            heard, result = "", (False, *butler.BROKEN)
        self.ear.rest()
        return result and self.reply(board, tick, heard, result)

    @property
    def again(self):
        """Cậu chạm nói câu mới trong lúc cầu nối còn bận với câu cũ."""
        return b"VOICE START" in self.events

    @property
    def can_announce(self):
        return speech.KEY_FILE.exists()

    def announce(self, board, tick):
        """Board đang hiện tin xong việc và rảnh loa (dòng NOTICE): nói một câu. Không nói được thì board tự "ting"."""
        if b"NOTICE" not in self.events:
            self.asked = 0
            return
        now = time.time()
        self.asked = self.asked or now
        if self.ear.began and now - self.asked < POLITE:  # có thể đang gọi Mavis
            return
        self.events -= {b"NOTICE", b"HUSH"}
        text = butler.finished([sec for at, sec in self.done if now - at < TOGETHER], time.localtime().tm_hour, self.said, mavis.english.on)
        try:
            if self.speak(board, tick, text, speech.LINES):
                self.done, self.said = [], text
        except (RuntimeError, TimeoutError) as e:
            print("[báo xong]", e, flush=True)
        self.ear.rest()

    def speak(self, board, tick, text, folder=None):
        """Tạo tiếng rồi gửi sang board, board phát ngay từ đoạn đầu. Trả về True nếu gửi trọn."""
        if not speech.KEY_FILE.exists():
            return False
        link, done = self.link, queue.Queue()

        def begin(samples):  # board từ chối khi tắt giọng đọc, giờ im lặng, hoặc cậu đã đóng câu trả lời
            board.write(f"SAY\t{samples}\n".encode())
            return link.wait(b"SAY ", 2) == b"SAY OK"

        def make():
            try:
                done.put(speech.say(text, folder))
            except Exception as e:
                done.put(RuntimeError(str(e)))

        if not begin(0):
            note("board không cho đọc: đã đóng, tắt giọng đọc hoặc giờ im lặng")
            return False
        threading.Thread(target=make, daemon=True).start()
        end = time.time() + 12
        while done.empty():
            if time.time() > end:
                raise TimeoutError("tạo tiếng quá lâu")
            tick()
            link.lines()
            if self.events & {b"HUSH", b"VOICE START"}:
                return False
            time.sleep(0.02)
        pcm = done.get()
        if isinstance(pcm, Exception):
            raise pcm
        total, at, bad, self.quiet_at = len(pcm) // 2, 0, 0, 0
        if not begin(total):
            return False
        while at < total:
            part = pcm[at * 2:(at + PART) * 2]
            head = b"W\t%d\t%d\t%08x\n" % (at, len(part) // 2, zlib.crc32(part))
            reply = link.request(head + part, b"W ").split()[1]
            if reply == b"STOP":
                return False
            bad = bad + 1 if int(reply) == at else 0
            if bad > 3:
                raise RuntimeError("tiếng bị hỏng khi truyền qua USB")
            at = int(reply)
            self.quiet_at = self.quiet_at or time.time() + total / speech.RATE + 0.15  # lúc board đọc xong, kể cả lúc bật loa
            tick()
        return True

    def wait_reply(self, tick, deadline):
        """Trả lời cho lệnh mới nhất gửi bộ nhận giọng; None nếu cậu hủy."""
        while time.time() < deadline:
            tick()
            self.link.lines()
            if b"VOICE CANCEL" in self.events:
                return None
            try:
                r = self.worker.replies.get(timeout=0.03)
            except queue.Empty:
                continue
            if r["id"] not in (None, self.worker.last):
                continue  # trả lời cho lần nói trước đã hủy
            if "error" in r:
                raise RuntimeError(r["error"])
            return r
        raise TimeoutError("bộ nhận giọng trả lời quá lâu")

    def listen(self, board, tick, words, deadline):
        if not PYTHON.exists() or not MODEL.exists():
            raise RuntimeError("chưa cài bộ nhận giọng trong .voice")
        events, link = self.events, self.link
        self.worker.start()
        got, sent, busy, began = 0, False, False, time.time()

        while True:
            ended = b"VOICE END" in events
            data = link.rest(got) if ended else link.peek(got)
            got += len(data) // 2
            self.worker.send(data, op="audio", reset=not sent, n=len(data))
            sent = True
            r = self.wait_reply(tick, deadline)
            if r is None:
                return None
            if ended:
                break
            if r["speech"] and r["tail"] > PAUSE or not r["speech"] and got > NO_SPEECH * 16000:
                board.write(b"STOP\n")
                if not r["speech"]:
                    return ""
                break
            pause = time.time() + 0.15
            while time.time() < pause:
                tick()
                link.lines()
                time.sleep(0.02)
        self.worker.send(op="text", words=words)
        r = self.wait_reply(tick, deadline)
        self.worker.used = time.time()
        return r and r["text"]
