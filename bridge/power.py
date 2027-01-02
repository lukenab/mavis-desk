"""Tắt, mở màn hình máy tính và cho máy ngủ bằng giọng nói. Hiểu ngay trên máy, 0 token. Cho máy ngủ thì phải hỏi lại."""
import ctypes
import re
import subprocess
import sys
from ctypes import byref, wintypes
from pathlib import Path

curtain = None  # tiến trình đang phủ đen màn hình
WHOSE = r"( (cua )?(may tinh|may|desktop|pc|laptop|tui|toi|minh))*"
SCREEN = r"(the |my |both |all )?(computer |pc |desktop |laptop )?(screens?|monitors?|displays?)"
PC = r"(the |my )?(computer|pc|laptop|desktop)"
OFF = (rf"(tat|dong)( het| ca)?( hai| cac)? man hinh{WHOSE}|(turn|switch|shut) off {SCREEN}|(turn|switch) {SCREEN} off|{SCREEN} (off|sleep)"
       rf"|sleep( mode)?|(sleep|off) ({SCREEN}|man hinh)|put {SCREEN} (to|into) sleep|(cho )?man hinh (ngu|sleep)")
ON = (rf"(mo|bat)( lai| sang)?( hai| cac)? man hinh{WHOSE}( len| lai)*|(turn|switch) (back )?on {SCREEN}|(turn|switch) {SCREEN} (back )?on"
      rf"|{SCREEN} (back )?on|wake( up)?( {SCREEN})?|(on|open|unlock|light up) ({SCREEN}|man hinh)|wake {SCREEN} up")
SLEEP = (r"(cho |dua )?(may tinh|may|desktop|pc|laptop)( nay)? (di )?(ngu|sleep)|sleep may( tinh)?|ngu may( tinh)?"
         rf"|put {PC} (to|into) sleep( mode)?|sleep {PC}|{PC} (to )?sleep")
SLIPS = ((r"\b(slip|slips|sleek|slept|sleeps|sleeping|slit|sleet|slick|sweep)\b", "sleep"),  # "Slip the screen"
         (r"\b(scream|screams|string|spring|screening|scrin|skin)\b", "screen"),
         (r"^(own|only|onl|un|one|and|arn) (?=(the |my )?screens?$)", "on "), (r"^(of|up) (?=(the |my )?screens?$)", "off "))
EDGE = r"(hey|hi|ok|okay|mavis|marvis|oi|please|can you|could you|hay|giup (tui|toi|minh)|di|nhe|nha|a|voi|giup|sir|now|ngay)"
YES = (r"(co|u|uh|um|ok|okay|oke|dung( roi)?|dong y|chac( chan)?|lam di|ngu di|cho ngu( di)?|yes|yeah|yep|yup|sure|do it|go ahead|please do|of course)"
       r"( (di|nhe|sir|mavis|please|co|yes))*")


def understand(heard, fold):
    """"off", "on", "sleep" hoặc None."""
    q = fold(heard)
    q = re.sub(rf"^({EDGE} )+", "", q)
    q = re.sub(rf"( {EDGE})+$", "", q)
    for wrong, right in SLIPS:
        q = re.sub(wrong, right, q)
    return next((op for op, pattern in (("off", OFF), ("on", ON), ("sleep", SLEEP)) if re.fullmatch(pattern, q)), None)


def order(text):
    """Haiku hiểu ra câu nghe sai là lệnh màn hình: "SCREEN off". Cho máy ngủ thì không nhận từ Haiku."""
    m = re.fullmatch(r"SCREEN (on|off)\.?", text.strip())
    return m and m[1]


def agreed(heard, fold):
    return bool(re.fullmatch(YES, re.sub(r"^((hey )?(mavis|marvis) )", "", fold(heard))))


class LastInput(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("tick", wintypes.DWORD)]


def last_input():
    got = LastInput(ctypes.sizeof(LastInput))
    ctypes.windll.user32.GetLastInputInfo(byref(got))
    return got.tick


def screens_off():
    """Phủ đen các màn hình (curtain.py), máy vẫn thức và Mavis vẫn nghe."""
    global curtain
    if curtain and curtain.poll() is None:
        return
    curtain = subprocess.Popen([sys.executable, str(Path(__file__).with_name("curtain.py"))], stdin=subprocess.PIPE,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def screens_on():
    """Bỏ màn đen. Nhích chuột một điểm nữa, phòng khi Windows đã tự tắt màn hình."""
    global curtain
    if curtain:
        curtain.stdin.close()  # curtain.py trả lại độ sáng cũ rồi thoát
        curtain = None
    for step in (1, -1):
        ctypes.windll.user32.mouse_event(1, step, 0, 0, 0)


def sleep():
    if not ctypes.WinDLL("powrprof").SetSuspendState(False, False, False):
        raise OSError("Windows không cho máy ngủ")
