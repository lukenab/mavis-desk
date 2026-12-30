"""Câu trả lời kiểu quản gia, tiếng Anh. Mỗi câu là (chữ hiện trên màn hình, chữ đem đọc):
tên phiên có dấu tiếng Việt vẫn hiện đủ, nhưng không đọc và không gửi ra ngoài. Màn hình chứa 4 dòng, 28 chữ mỗi dòng."""
import re
import textwrap
import time
from datetime import datetime
from random import choice

import mavis

NUMBERS = "no one two three four five six seven eight nine ten".split()
# Việc đang làm (chuỗi do mavis.describe viết) -> chỉ nói loại việc, không đọc tên file hay nội dung lệnh
DOING = [
    (r"Chờ cậu duyệt kế hoạch", "awaiting your verdict on a plan"),
    (r"Đang hỏi cậu", "waiting on your answer"),
    (r"Chờ cậu cho phép", "awaiting your approval"),
    (r"(Chạy lệnh|Chạy nền):.*(\btests?\b|kiểm thử|kiểm tra)", "running its tests"),
    (r"(Chạy lệnh|Chạy nền):.*(\bbuild|\bcompile|biên dịch)", "building the project"),
    (r"Chạy lệnh", "running a command"),
    (r"Chạy nền", "running a background task"),
    (r"Chờ trợ lý phụ", "waiting on its subagents"),
    (r"Đang xem kết quả", "reviewing the results"),
    (r"Đang đọc yêu cầu", "reading your request"),
    (r"Đang suy nghĩ", "thinking it over"),
    (r"Đang viết", "writing its reply"),
    (r"Đang bắt đầu", "just getting started"),
    (r"(Sửa|Viết) ", "editing files"),
    (r"Đọc ", "reading files"),
    (r"Tìm ", "searching the files"),
    (r"Tra web", "researching online"),
    (r"Giao trợ lý phụ", "briefing a subagent"),
]


def same(text):
    return text, text


def count(n):
    return NUMBERS[n] if n < len(NUMBERS) else str(n)


def many(n, thing):
    return f"{count(n)} {thing}{'' if n == 1 else 's'}".capitalize()


def who(s):
    """(tên hiện, tên đọc)"""
    shown = mavis.clean(s["name"], 24)
    plain = shown.rstrip("…").strip()
    return shown, plain if plain.isascii() else ""


def about_one(template, s, unnamed="that session"):
    """Điền tên vào chỗ {who}. Tên không đọc được thì thay bằng unnamed."""
    shown, spoken = who(s)
    said = template.replace("{who}", spoken or unnamed)
    return template.replace("{who}", shown), said[0].upper() + said[1:]


def doing(s):
    text = next((en for vi, en in DOING if re.match(vi, s["activity"], re.I)), "hard at work")
    if s["state"] == mavis.WAITING and not text.startswith(("awaiting", "waiting on your")):
        return "awaiting your approval"
    return text


def minutes(sec):
    m = int(sec) // 60
    if m < 1:
        return "less than a minute"
    if m < 60:
        return f"{m} minute{'' if m == 1 else 's'}"
    h = m // 60 if m < 1440 else m // 1440
    return f"over {count(h)} {'hour' if m < 1440 else 'day'}{'' if h == 1 else 's'}"


def moment(at, now):
    """15:47, hoặc Thursday 12:00 nếu khác ngày"""
    t = datetime.fromtimestamp(at)
    return f"{t:%H:%M}" if t.date() == datetime.fromtimestamp(now).date() else f"{t:%A} {t:%H:%M}"


def session(s):
    if s["state"] == mavis.IDLE:
        return about_one(choice(("{who} is at rest, sir. Its work is done.", "{who} has finished, sir, and awaits instructions.")), s)
    text = "{who} is " + doing(s) + ", sir."
    took = minutes(s["elapsed"])
    text += f' Step {s["step"]} of {s["total"]}, {took} in.' if s["total"] else f" {took[0].upper()}{took[1:]} in."
    if s["agents"]:
        n = len(s["agents"])
        full = text + f' {many(n, "subagent")} assisting.'
        if len(textwrap.wrap(about_one(full, s)[0], 28)) <= 4:  # tên dài thì bỏ bớt câu cuối cho vừa màn hình
            text = full
    return about_one(text, s)


def sessions(items, waiting_only):
    waiting = [s for s in items if s["state"] == mavis.WAITING]
    active = [s for s in items if s["state"] != mavis.IDLE]
    if waiting_only and not waiting:
        return same(choice(("Nothing requires you at present, sir.", "No one is waiting on you, sir. Do enjoy the peace.")))
    if not active:
        return same(choice(("All quiet, sir. Nothing is running at present.", "Nothing is running, sir. A rare moment of calm.")))
    if waiting_only and len(waiting) == 1:
        return about_one(f"One session requires your attention, sir: {{who}}, {doing(waiting[0])}.", waiting[0], "one I shall leave on screen")
    if not waiting_only and waiting:
        head = f'{many(len(active), "session")} {"is" if len(active) == 1 else "are"} running, sir.'
        return about_one(head + " {who} requires your attention.", waiting[0], "one of them")
    group = waiting if waiting_only else active
    verb = "require your attention" if waiting_only else "is running" if len(group) == 1 else "are running"
    head = f'{many(len(group), "session")} {verb}, sir'

    def listing(names):
        rest = len(group) - len(names)
        parts = names + ([f'{count(rest)} other{"" if rest == 1 else "s"}'] if rest else [])
        text = f"{head}: {', '.join(parts[:-1])}{' and ' if parts[1:] else ''}{parts[-1]}." if names else head + "."
        return text if len(textwrap.wrap(text, 28)) <= 4 else listing(names[:-1])

    return listing([who(s)[0] for s in group[:2]]), listing([n for s in group[:2] if (n := who(s)[1])])


def usage(q, u):
    if not u.value:
        return same("I have no usage figures yet, sir. Do try again shortly.")
    now, seen = time.time(), {}
    week, five = bool(re.search(r"\b(tuan|week|weekly)\b", q)), bool(
        re.search(r"\b(5|nam|five) ?(gio|h|hours?)\b", q))
    reset_only = bool(re.search(r"\blam moi\b|\bresets?\b", q))
    for key in ("five", "week"):
        pct, reset = u.value[key]
        if pct < 0 or week != five and week != (key == "week"):
            continue
        eta = mavis.forecast(pct, reset, mavis.WINDOWS[key], u.fetched)[0]
        left = max(0, 100 - pct)
        fate = f"gone by {moment(eta, now)}" if left and eta > now else "enough to last" if eta == 0 else ""
        seen[key] = left, moment(reset, now) if reset > now else "", fate
    if not seen:
        return same("I have no figure for that one, sir.")
    if len(seen) == 2:
        (a, a_reset, a_fate), (b, b_reset, b_fate) = seen["five"], seen["week"]
        if reset_only and a_reset and b_reset:
            return same(f"The five-hour window resets at {a_reset}, sir, and the week on {b_reset}.".replace(
                f"on {b_reset}", f"{'on' if ' ' in b_reset else 'at'} {b_reset}"))
        return same(f"{a} percent left in the five-hour window, sir{a_fate and ', ' + a_fate}. "
                    f"The week has {b} percent{b_fate and ', ' + b_fate}.")
    (key, (left, reset, fate)), = seen.items()
    name = "five-hour window" if key == "five" else "weekly allowance"
    when = f"{'on' if ' ' in reset else 'at'} {reset}"
    if not left:
        return same(f"The {name} is spent, sir." + (f" It resets {when}." if reset else ""))
    if reset_only and reset:
        return same(f"The {name} resets {when}, sir. {left} percent remains.")
    end = fate and ", " + fate
    if left <= 15:
        return same(f"Do pace yourself, sir. Only {left} percent of the {name} remains{end}.")
    if left >= 60:
        return same(choice((f"Plenty in reserve, sir. {left} percent of the {name} remains{end}.",
                            f"The {name} has {left} percent left, sir{end}.")))
    return same(f"The {name} has {left} percent left, sir{end}.")


SILENCE = same("I heard nothing, sir. Tap me and try once more.")
BROKEN = same("My hearing has failed me, sir. Do try again.")


def refuse():
    return same(choice(("I'm afraid that is beyond me for now, sir. Try your limits, or what a session is doing.",
                        "Not within my powers yet, sir. Ask me about your limits or your sessions.")))
