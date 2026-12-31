"""Lịch trên Nexus: chỉ đọc, bằng khóa cậu tạo trong Cài đặt → Tài khoản → Mavis (lưu bằng tools/nexus_key.py).
Giờ nhắc theo đúng cài đặt trên Nexus. Lịch tải về được giữ trên máy để mất mạng vẫn nhắc."""
import ctypes
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from ctypes import wintypes
from datetime import datetime, timedelta

import speech

URL = os.environ.get("MAVIS_NEXUS_URL", "https://www.nexusworkspace.id.vn")
KEY_FILE = speech.VOICE_DIR / "nexus.key"
FILE = speech.VOICE_DIR / "nexus.json"
EVERY = 900         # giây; mỗi lần đọc đánh thức cơ sở dữ liệu của Nexus khoảng 5 phút, đọc dày hơn sẽ tốn giờ chạy miễn phí
RETRY = 120         # giây, sau khi mất mạng
AWAY = 600          # giây không đụng chuột phím thì thôi không đọc
FRESH = 60          # giây; hỏi lịch mà bản đang có cũ hơn thế thì đọc lại
LATE = 10 * 60      # việc có giờ đã qua lâu hơn thế thì thôi nhắc
LATE_DAY = 12 * 3600  # việc chỉ có ngày thì nhắc trễ tới chừng này
SNOOZE = 10 * 60
MAX_SNOOZE = 3      # như Nexus
DEFAULTS = dict(remindOn=True, remindBefore=15, remindAt="07:00", quietOn=True, quietFrom="22:00", quietTo="07:00")
DAYS = "Mon Tue Wed Thu Fri Sat Sun".split()
NUMBERS = "No one two three four five six seven eight nine ten".split()


class NoRedirect(urllib.request.HTTPRedirectHandler):  # khóa không được đi theo sang trang khác
    def redirect_request(self, *a):
        return None


def fetch(key, url=None, timeout=20):
    req = urllib.request.Request((url or URL) + "/api/device/tasks", headers={"Authorization": "Bearer " + key, "User-Agent": "mavis-desk"})
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=timeout) as r:
            d = json.loads(r.read())
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise PermissionError("Nexus không nhận khóa này, có thể đã ngắt kết nối hoặc đã tạo khóa mới") from None
        raise RuntimeError(f"Nexus báo lỗi {e.code}") from None
    except (OSError, ValueError) as e:
        raise RuntimeError(f"không đọc được lịch từ Nexus: {e}") from None
    tasks = [dict(id=str(t["id"]), title=str(t["title"] or ""), date=t["date"], time=t["time"] or "", remind=t["remind"]) for t in d["tasks"]]
    return tasks, {**DEFAULTS, **{k: v for k, v in d["settings"].items() if k in DEFAULTS and v is not None}}


def when(task, clock="00:00"):
    return datetime.fromisoformat(f'{task["date"]}T{task["time"] or clock}')


def quiet(now, s):
    if not s["quietOn"]:
        return False
    a, b, t = s["quietFrom"], s["quietTo"], f"{now:%H:%M}"
    return a != b and (a <= t < b if a < b else t >= a or t < b)


def remind_at(task, s):
    """(lúc nhắc, lúc hết nhắc, mã) như lib/reminders.ts của Nexus; None nếu việc này không nhắc."""
    asked = task["remind"]
    if asked is not None and asked < 0 or not task["time"] and asked is None:
        return None
    ahead = s["remindBefore"] if asked is None else asked
    at = when(task, s["remindAt"])
    return (at - timedelta(minutes=ahead), at + timedelta(seconds=LATE if task["time"] else LATE_DAY),
            f'{task["id"]}:{task["date"]}T{task["time"]}:{ahead}')


def title_of(task):
    return " ".join(task["title"].split()) or "Việc chưa đặt tên"


def spoken_title(task):
    """Tên có dấu tiếng Việt thì giọng tiếng Anh đọc không ra, nên không đọc."""
    t = title_of(task)
    return t if t.isascii() and task["title"].strip() else ""


def spoken_time(t):
    return f"{t.hour % 12 or 12}{f':{t:%M}' if t.minute else ''} {'AM' if t.hour < 12 else 'PM'}"


def ahead_text(minutes):
    if minutes < 60:
        return f"{minutes} minute{'' if minutes == 1 else 's'}"
    h = round(minutes / 60)
    if h < 24:
        return f"{h} hour{'' if h == 1 else 's'}"
    d = round(h / 24)
    return f"{d} day{'' if d == 1 else 's'}"


def spoken_reminder(tasks, now):
    if len(tasks) > 1:
        return f"{count(len(tasks))} tasks are coming up, sir."
    t, name = tasks[0], spoken_title(tasks[0])
    if not t["time"]:
        days = (when(t).date() - now.date()).days
        day = "today" if days <= 0 else "tomorrow" if days == 1 else f"in {days} days"
        return f"{name} is due {day}, sir." if name else f"You have a task due {day}, sir."
    left = -int(-(when(t) - now).total_seconds() // 60)
    if left > 0:
        return f"{name or 'You have a task'} in {ahead_text(left)}, sir."
    return f"It is time for {name or 'your task'}, sir."


def heading(tasks, now, english):
    """Tiêu đề khi board không tự đếm ngược được: nhiều việc cùng lúc, hoặc việc chỉ có ngày."""
    if len(tasks) > 1:
        return f"{len(tasks)} tasks coming up" if english else f"{len(tasks)} việc sắp tới giờ"
    days = (when(tasks[0]).date() - now.date()).days
    if days <= 0:
        return "Due today" if english else "Việc hôm nay"
    if days == 1:
        return "Due tomorrow" if english else "Việc ngày mai"
    return f"Due in {days} days" if english else f"Còn {days} ngày"


def count(n):
    return NUMBERS[n].capitalize() if n < len(NUMBERS) else str(n)


# ---------------------------------------------------------------- hỏi lịch

# Câu chỉ gồm các chữ này thì tự trả lời. Có chữ lạ ("họp EXE lúc mấy giờ") thì để Haiku xem lịch rồi trả lời.
WORDS = set("""what which s is are do does i i'm have has got on in the my for me a any anything there today tonight tomorrow next now up coming
upcoming due task tasks schedule agenda calendar plan plans planned to tell show read please can could you and of this week overdue late how many much
left hey mavis marvis list all sir be will need must should am day work about when time nexus remind first morning afternoon evening
hom nay ngay mai toi nay toi minh tui co viec lich gi nao khong bao nhieu may tiep theo sap den han qua tre la cho xem doc coi nhe nha di oi vay nua tuan con
phai lam cua trong can the nen luc may gio chieu sang trua""".split())
ABOUT = re.compile(r"\b(tasks?|schedule|agenda|calendar|due|overdue|deadlines?|meetings?|appointments?|exams?|plans?|planned|free|busy"
                   r"|lich|viec|han nop|hop|(ky|bai|lich) thi|ke hoach)\b")
ASKS = re.compile(ABOUT.pattern + r"|\b(i have|have i|i got|anything( on| for)? (today|tonight|tomorrow|this|next)|what (s|is) ((up|coming|on|for|planned) )?(next|on|for|up|in my nexus))\b"
                  r"|\bwhat (s |is )?(the |my )?next\b|\bshould i do\b|\bto do\b|\b(phai|nen|can) lam\b"
                  r"|\bco gi\b|\btiep theo\b")
OTHER = re.compile(r"\bneeds? (me|my)\b|\bcan (toi|tui|minh)\b")  # "có gì cần tôi không": hỏi phiên Claude


def about(q):
    """Câu hỏi có nhắc tới lịch không (q đã bỏ dấu)."""
    return bool(ABOUT.search(q))


def ask(q, tasks, now):
    """(chữ hiện, chữ đọc) cho câu hỏi lịch đơn giản, None nếu không phải."""
    if not set(q.split()) <= WORDS or not ASKS.search(q) or OTHER.search(q):
        return None
    today = now.date()
    day = lambda t: when(t).date()
    late = [t for t in tasks if day(t) < today or t["time"] and when(t) < now]
    ahead = [t for t in tasks if t not in late]
    if re.search(r"\boverdue\b|\blate\b|\b(qua han|tre)\b", q):
        return listing(late, "overdue", now)
    if re.search(r"\b(tomorrow|mai)\b", q):
        return listing([t for t in ahead if (day(t) - today).days == 1], "tomorrow", now)
    if re.search(r"\b(week|tuan)\b", q):
        end = today + timedelta(days=6 - today.weekday())
        return listing([t for t in ahead if day(t) <= end], "this week", now)
    if re.search(r"\b(next|upcoming|coming|tiep theo|sap|when|time|luc nao|khi nao|may gio)\b", q) and "today" not in q and "hom nay" not in q:
        timed = [t for t in ahead if t["time"]] or ahead
        return listing(timed[:1], "next", now) if timed else ("Nothing ahead, sir.",) * 2
    return listing([t for t in ahead if day(t) == today], "today", now)


def listing(tasks, span, now):
    if not tasks:
        return (f"Nothing {span}, sir.",) * 2
    first = next((t for t in tasks if t["time"]), tasks[0]) if span != "overdue" else tasks[-1]
    at, days = when(first), (when(first).date() - now.date()).days
    day = "" if days == 0 or span == "tomorrow" else " tomorrow" if days == 1 else f" on {at:%A}" if 0 < days < 7 else f" on {at:%B} {at.day}"
    shown, said = title_of(first), spoken_title(first)
    shown = shown if len(shown) <= 40 else shown[:39].rstrip() + "…"
    clock = (f" at {at:%H:%M}", f" at {spoken_time(at)}") if first["time"] else ("", "")
    tail = [day + c for c in clock]
    if span == "next":
        return f"{shown}{tail[0]}, sir.", f"{said or 'A task'}{tail[1]}, sir."
    head = f"{count(len(tasks))} {span}, sir"
    if len(tasks) == 1:
        return f"{head}: {shown}{tail[0]}.", f"{head}{f': {said}' if said else ''}{tail[1]}."
    lead = "The latest is" if span == "overdue" else "First," if first["time"] else "One is"
    return f"{head}. {lead} {shown}{tail[0]}.", f"{head}. {lead} {said or 'one'}{tail[1]}."


def records(tasks, now, most=25):
    """Lịch gửi cho Haiku khi câu hỏi nhắc tới lịch."""
    near = [t for t in tasks if when(t).date() >= now.date() - timedelta(days=7)][:most]
    return "\n".join([f'- {when(t):%a %Y-%m-%d}{" " + t["time"] if t["time"] else ""}: {title_of(t)[:80]}' for t in near] or ["- nothing scheduled"])


# ---------------------------------------------------------------- màn hình

def lines(tasks, now, english):
    """(số việc còn lại hôm nay, [(lúc, tên)]) cho trang Chính."""
    today = now.date()
    ahead = [t for t in tasks if when(t).date() > today or when(t).date() == today and (not t["time"] or when(t) > now)]

    def label(t):
        d = when(t).date()
        days = (d - today).days
        if not days:
            return t["time"] or ("Today" if english else "Nay")
        if days == 1:
            return "Tmrw" if english else "Mai"
        if days < 7:
            return DAYS[d.weekday()] if english else "CN" if d.weekday() == 6 else f"T{d.weekday() + 2}"
        return f"{d:%m/%d}" if english else f"{d:%d/%m}"
    return sum(when(t).date() == today for t in ahead), [(label(t), title_of(t)) for t in ahead[:3]]


def idle_seconds():
    class Info(ctypes.Structure):
        _fields_ = [("size", wintypes.UINT), ("time", wintypes.DWORD)]
    info = Info(ctypes.sizeof(Info))
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info))
    return ((ctypes.windll.kernel32.GetTickCount() - info.time) & 0xFFFFFFFF) / 1000


class Nexus:
    def __init__(self):
        self.tasks, self.settings, self.told, self.later, self.times = [], dict(DEFAULTS), {}, {}, {}
        self.next = 0  # lúc đọc lịch lần tới
        self.fetched, self.tried, self.refused, self.busy, self.got, self.error, self.last = 0, 0, 0, False, None, "", []
        try:
            d = json.loads(FILE.read_text(encoding="utf-8"))
            self.tasks, self.settings, self.told, self.later, self.times = (
                d["tasks"], {**DEFAULTS, **d["settings"]}, d["told"], d["later"], d["times"])
        except (OSError, ValueError, KeyError, TypeError):
            pass

    @property
    def connected(self):
        """Đã lưu khóa và Nexus chưa từ chối khóa đó."""
        try:
            return KEY_FILE.stat().st_mtime > self.refused
        except OSError:
            return False

    def save(self):
        FILE.parent.mkdir(exist_ok=True)
        part = FILE.with_suffix(".tmp")
        part.write_text(json.dumps(dict(tasks=self.tasks, settings=self.settings, told=self.told, later=self.later, times=self.times), ensure_ascii=False), encoding="utf-8")
        part.replace(FILE)

    def refresh(self):
        """Đọc lịch ở luồng phụ. Trả về ngay."""
        if self.busy or not self.connected:
            return
        self.busy, self.tried = True, time.time()
        self.next = self.tried + EVERY

        def run():
            try:
                self.got = fetch(speech.load_key(KEY_FILE))
            except PermissionError as e:
                self.got = e
            except Exception as e:
                self.got = RuntimeError(str(e))
            self.busy = False
        self.got = None
        threading.Thread(target=run, daemon=True).start()

    def poll(self):
        """Gọi đều trong vòng lặp chính: nhận lịch vừa đọc, tới hạn thì đọc tiếp."""
        got = None if self.busy else self.got
        if got:
            self.got = None
        if isinstance(got, Exception):
            if str(got) != self.error:
                print("[nexus]", got, flush=True)
            self.error = str(got)
            if isinstance(got, PermissionError):  # đã ngắt kết nối: quên luôn lịch đang giữ
                self.refused, self.tasks = self.tried, []
                self.save()
            else:
                self.next = self.tried + RETRY
        elif got:
            (self.tasks, self.settings), self.fetched, self.error = got, time.time(), ""
            self.save()
        if self.connected and (KEY_FILE.stat().st_mtime > self.tried or time.time() >= self.next and idle_seconds() < AWAY):
            self.refresh()

    def fresh(self, tick, wait=3):
        """Hỏi lịch thì đọc lại trước đã, nhưng không chờ lâu."""
        if time.time() - self.fetched > FRESH:
            self.refresh()
            end = time.time() + wait
            while self.busy and time.time() < end:
                tick()
                time.sleep(0.03)
            self.poll()

    def due(self, now=None, mark=True):
        """Những việc tới giờ nhắc mà chưa nhắc. mark: coi như đã nhắc luôn."""
        now = now or datetime.now()
        if not self.connected or not self.settings["remindOn"]:
            return []
        out, stamp = [], now.timestamp()
        for t in self.tasks:
            r = remind_at(t, self.settings)
            if not r:
                continue
            at, end, key = r
            snoozed = self.later.get(key)
            if snoozed and stamp >= snoozed or not snoozed and key not in self.told and at <= now < end:
                out.append((t, key))
        if out and mark:
            for _, key in out:
                self.later.pop(key, None)
                self.told[key] = stamp
            self.last = [k for _, k in out]
            self.told = {k: v for k, v in self.told.items() if stamp - v < 40 * 86400}
            keys = {r[2] for t in self.tasks if (r := remind_at(t, self.settings))}
            self.later = {k: v for k, v in self.later.items() if k in keys}  # việc đã xong hoặc đổi giờ
            self.times = {k: v for k, v in self.times.items() if k in keys}
            self.save()
        return [t for t, _ in out]

    @property
    def can_snooze(self):
        """Lời nhắc vừa hiện còn được nhắc lại nữa không."""
        return all(self.times.get(k, 0) < MAX_SNOOZE for k in self.last)

    def snooze(self, now=None):
        """Cậu bấm "Nhắc lại sau 10 phút" trên lời nhắc đang hiện."""
        if not self.can_snooze:
            return
        for key in self.last:
            self.times[key] = self.times.get(key, 0) + 1
            self.later[key] = (now or datetime.now()).timestamp() + SNOOZE
        self.last = []
        self.save()
