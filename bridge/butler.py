"""Câu trả lời kiểu quản gia, tiếng Anh. Mỗi câu là (chữ hiện trên màn hình, chữ đem đọc):
tên phiên có dấu tiếng Việt vẫn hiện đủ, nhưng không đọc và không gửi ra ngoài. Màn hình chứa 4 dòng, 28 chữ mỗi dòng."""
import re
import time
from datetime import datetime, timedelta
from random import choice, random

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
        return about_one(choice(("{who} is done, sir.", "{who} has finished, sir.")), s)
    took = minutes(s["elapsed"])
    more = f'Step {s["step"]} of {s["total"]}.' if s["total"] else f"{took[0].upper()}{took[1:]} in."
    return about_one(f"{{who}} is {doing(s)}, sir. {more}", s)


def sessions(items, waiting_only):
    waiting = [s for s in items if s["state"] == mavis.WAITING]
    active = [s for s in items if s["state"] != mavis.IDLE]
    if waiting_only and not waiting:
        return same(choice(("Nothing needs you, sir.", "All clear, sir.")))
    if not active:
        return same(choice(("All quiet, sir.", "Nothing running, sir.")))
    if waiting_only and len(waiting) == 1:
        return about_one(f"{{who}} is {doing(waiting[0])}, sir.", waiting[0], "one session")
    group = waiting if waiting_only else active
    head = count(len(group)).capitalize() + (" need you, sir" if waiting_only else " running, sir")
    if not waiting_only and waiting:
        return about_one(head + ". {who} needs you.", waiting[0], "One of them")

    def listing(names):
        rest = len(group) - len(names)
        parts = names + ([f'{count(rest)} other{"" if rest == 1 else "s"}'] if rest else [])
        return f"{head}: {', '.join(parts[:-1])}{' and ' if parts[1:] else ''}{parts[-1]}." if names else head + "."

    return listing([who(s)[0] for s in group[:2]]), listing([n for s in group[:2] if (n := who(s)[1])])


def usage(q, u):
    if not u.value:
        return same("No figures yet, sir.")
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
        fate = f"gone by {moment(eta, now)}" if left and eta > now else ""
        seen[key] = left, moment(reset, now) if reset > now else "", fate
    if not seen:
        return same("No figure for that one, sir.")
    if len(seen) == 2:
        (a, a_reset, _), (b, b_reset, _) = seen["five"], seen["week"]
        if reset_only and a_reset and b_reset:
            return same(f"At {a_reset}, sir, and {b_reset} for the week.")
        if not a and a_reset:
            return same(f"Spent until {a_reset}, sir, and {b} for the week.")
        return same(f"{'Only ' if a <= 15 else ''}{a} percent left, sir, and {b} for the week.")  # giờ hết đã có trên thẻ
    (left, reset, fate), = seen.values()
    if not left:
        return same(f"Spent until {reset}, sir." if reset else "Spent, sir.")
    if reset_only and reset:
        return same(f"{'On' if ' ' in reset else 'At'} {reset}, sir.")
    end = fate and ", " + fate
    if left <= 15:
        return same(f"Only {left} percent left, sir{end}.")
    if left >= 60:
        return same(choice((f"Plenty in reserve, sir. {left} percent{end}.", f"{left} percent left, sir{end}.")))
    return same(f"{left} percent left, sir{end}.")


def clock(time_too, date_too, days=0, now=None):
    """Giờ và ngày của máy tính. Màn hình ghi 15:47 cho khớp đồng hồ, đọc thì nói 3:47 PM."""
    now = now or datetime.now()
    day = now + timedelta(days=days)
    date = f"{day:%A}, {day:%B} {day.day}"
    if not time_too:
        return same(f"{date}, sir.")
    spoken = f"{now.hour % 12 or 12}{f':{now:%M}' if now.minute else ''} {'AM' if now.hour < 12 else 'PM'}"
    end = f", sir. {date}." if date_too else ", sir."
    return f"It's {now:%H:%M}{end}", f"It's {spoken}{end}"


def hello(hour, back=False):
    """Câu chào khi laptop vừa bật (back: vừa thức dậy). Mỗi buổi một câu cố định, tạo tiếng một lần rồi dùng lại."""
    part = "morning" if 4 <= hour < 12 else "afternoon" if 12 <= hour < 18 else "evening"
    return f"Good {part}, sir. " + ("Welcome back." if back else "Mavis is online and at your service.")


def greet(hour):
    """Khi cậu chỉ gọi tên. Ít câu, để tiếng đã tạo được dùng lại, đáp ngay."""
    part = "morning" if 4 <= hour < 12 else "afternoon" if 12 <= hour < 18 else "evening"
    return choice(("How may I help, sir?", "What do you need, sir?", "At your service, sir. What will it be?",
                   f"Good {part}, sir. How may I help?"))


# Câu báo Claude xong việc, tạo tiếng một lần rồi giữ mãi (speech.LINES). Mavis chỉ biết Claude đã dừng, nên không khen kết quả.
DONE = ("The work is done, sir.", "All finished, sir.", "Claude has finished, sir.", "Ready for your review, sir.",
        "Your results are in, sir.", "That's one off the list, sir.")
DONE_WRY = ("Finished, sir. You may look impressed.", "Done, sir. I barely heard a complaint.",
            "Finished, sir. Shall we call it teamwork?")
DONE_LONG = "Finished at last, sir. That was a long one."
DONE_LATE = "Done, sir. Perhaps some rest now?"
DONE_MANY = "Several tasks are done, sir."
# Cùng ý đó khi màn hình đang để tiếng Việt, theo thứ tự (thường, hóm, việc dài, khuya, nhiều việc)
DONE_VI = (("Việc xong rồi cậu.", "Claude làm xong rồi cậu.", "Xong rồi, mời cậu xem lại.", "Có kết quả rồi cậu.", "Xong thêm một việc rồi cậu."),
           ("Xong rồi, không ai than vãn gì cả.", "Xong rồi, tính là công của cả hai nhé."),
           "Cuối cùng cũng xong, việc này lâu thật.", "Xong rồi, khuya rồi cậu nghỉ chút đi.", "Mấy việc cùng xong rồi cậu.")
LONG_JOB = 20 * 60  # giây


def finished(jobs, hour, last="", en=True):
    """jobs: số giây mỗi việc vừa xong đã chạy; last: câu vừa nói lần trước, không nói lại; en: nói tiếng Anh hay tiếng Việt."""
    plain, wry, long, late, many = (DONE, DONE_WRY, DONE_LONG, DONE_LATE, DONE_MANY) if en else DONE_VI
    if len(jobs) > 1:
        return many
    if jobs and jobs[0] >= LONG_JOB and last != long:
        return long
    if (hour >= 23 or hour < 5) and last != late:
        return late
    return choice([line for line in (wry if random() < 0.2 else plain) if line != last])


SILENCE = same("I heard nothing, sir.")
BROKEN = same("My hearing failed, sir. Do try again.")


UNREACHABLE = same("I cannot reach Claude, sir.")
NO_NEXUS = same("Nexus is not connected, sir.")
def saving(clock):
    """Hạn mức Claude gần cạn nên không hỏi Haiku."""
    return same(f"Your Claude limit is nearly spent, sir. Ask me that after {clock}.")


def refuse():
    return same(choice(("Beyond me for now, sir.", "Not within my powers yet, sir.")))
