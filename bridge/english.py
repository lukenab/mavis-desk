"""Chữ của cầu nối bằng tiếng Anh. Trong máy luôn dùng tiếng Việt, chỉ dịch lúc gửi sang board.
Tên phiên và mô tả lệnh do Claude viết thì giữ nguyên."""
import re

on = False  # board báo bằng dòng LANG
DAYS = dict(T2="Mon", T3="Tue", T4="Wed", T5="Thu", T6="Fri", T7="Sat", CN="Sun")
ACTIVITY = [
    (r"Chờ cậu cho phép: (.*)", lambda m: "Needs approval: " + activity(m[1])),
    (r"Chờ cậu duyệt kế hoạch", "Waiting for plan approval"),
    (r"Chờ trợ lý phụ làm xong", "Waiting for subagents"),
    (r"Đang hỏi cậu một câu", "Asking you a question"),
    (r"Đang đọc yêu cầu", "Reading the request"),
    (r"Đang suy nghĩ", "Thinking"),
    (r"Đang viết câu trả lời", "Writing the reply"),
    (r"Đang xem kết quả", "Checking the results"),
    (r"Đang bắt đầu", "Starting"),
    (r"Đã xong, chờ việc mới", "Done, waiting for work"),
    (r"Chạy nền: một lệnh", "Background: a command"),
    (r"Chạy nền: (.*)", r"Background: \1"),
    (r"Chạy lệnh: (.*)", r"Run: \1"),
    (r"Tra web: (.*)", r"Search web: \1"),
    (r"Giao trợ lý phụ: (.*)", r"Brief subagent: \1"),
    (r"Dùng kỹ năng (.*)", r"Use skill \1"),
    (r"Dùng (.*)", r"Use \1"),
    (r"Sửa (.*)", r"Edit \1"),
    (r"Viết (.*)", r"Write \1"),
    (r"Đọc (.*)", r"Read \1"),
    (r"Tìm (.*)", r"Search \1"),
    (r"Trợ lý phụ", "Subagent"),
]
NOTICE = [
    (r"Claude cần cậu", "Claude needs you"),
    (r"Xong việc rồi", "Job done"),
    (r"Sắp hết, cậu nên để dành cho việc quan trọng\.", "Nearly used up. Save it for what matters."),
    (r"Đã dùng nhiều, cậu để ý nhé\.", "Getting high. Keep an eye on it."),
    (r"Hiện dùng (.*)\.", r"Now at \1."),
    (r"Hạn mức (5 giờ|tuần): (.*)", lambda m: f"{window(m[1])} limit: {m[2]}"),
    (r"Hạn mức (5 giờ|tuần) đã làm mới", lambda m: f"{window(m[1])} limit reset"),
    (r"Hạn mức (5 giờ|tuần) sẽ hết sớm", lambda m: f"{window(m[1])} limit: early end"),
    (r"Với nhịp này, (.*) là hết, sớm hơn giờ làm mới (.*)\.",
     lambda m: f"At this pace it runs out at {moment(m[1])}, {span(m[2])} before the reset."),
]


def window(vi):
    return "5-hour" if vi == "5 giờ" else "Weekly"


def moment(vi):
    """T5 12g -> Thu 12h"""
    return re.sub(r"^(T[2-7]|CN) (\d+)g$", lambda m: f"{DAYS[m[1]]} {m[2]}h", vi)


def span(vi):
    """1n20g, 1g30, 25p -> 1d20h, 1h30, 25m"""
    return vi.translate(str.maketrans("ngp", "dhm"))


def change(rules, text):
    for vi, en in rules:
        if m := re.fullmatch(vi, text, re.S):
            return en(m) if callable(en) else m.expand(en)
    return text


def activity(text):
    return change(ACTIVITY, text) if on else text


def notice(title, text):
    if not on:
        return title, text
    done = change(NOTICE, text)
    if title == "Claude cần cậu":  # "tên phiên: việc đang làm", tên cũng có thể có dấu hai chấm
        for m in re.finditer(": ", text):
            if (en := activity(text[m.end():])) != text[m.end():]:
                done = text[:m.end()] + en
                break
    elif title == "Xong việc rồi":
        done = text
    return change(NOTICE, title), done
