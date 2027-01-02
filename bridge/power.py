"""Tắt, mở màn hình máy tính và cho máy ngủ bằng giọng nói. Hiểu ngay trên máy, 0 token. Cho máy ngủ thì phải hỏi lại."""
import ctypes
import re
import threading
import time
from ctypes import byref, c_void_p, wintypes

HOLD = 3 * 3600  # giây tối đa giữ máy thức sau khi tắt màn hình, để quên thì máy vẫn tự ngủ
WHOSE = r"( (cua )?(may tinh|may|desktop|pc|laptop|tui|toi|minh))*"
SCREEN = r"(the |my |both |all )?(computer |pc |desktop |laptop )?(screens?|monitors?|displays?)"
PC = r"(the |my )?(computer|pc|laptop|desktop)"
OFF = rf"(tat|dong)( het| ca)?( hai| cac)? man hinh{WHOSE}|(turn|switch|shut) off {SCREEN}|(turn|switch) {SCREEN} off|{SCREEN} off"
ON = (rf"(mo|bat)( lai| sang)?( hai| cac)? man hinh{WHOSE}( len| lai)*|(turn|switch) (back )?on {SCREEN}|(turn|switch) {SCREEN} (back )?on"
      rf"|{SCREEN} (back )?on|wake( up)? {SCREEN}")
SLEEP = (r"(cho |dua )?(may tinh|may|desktop|pc|laptop)( nay)? (di )?(ngu|sleep)|sleep( may( tinh)?| mode)?|ngu may( tinh)?"
         rf"|put {PC} (to|into) sleep( mode)?|sleep {PC}|{PC} (to )?sleep")
EDGE = r"(hey|hi|ok|okay|mavis|marvis|oi|please|can you|could you|hay|giup (tui|toi|minh)|di|nhe|nha|a|voi|giup|sir|now|ngay)"
YES = (r"(co|u|uh|um|ok|okay|oke|dung( roi)?|dong y|chac( chan)?|lam di|ngu di|cho ngu( di)?|yes|yeah|yep|yup|sure|do it|go ahead|please do|of course)"
       r"( (di|nhe|sir|mavis|please|co|yes))*")


def understand(heard, fold):
    """"off", "on", "sleep" hoặc None."""
    q = fold(heard)
    q = re.sub(rf"^({EDGE} )+", "", q)
    q = re.sub(rf"( {EDGE})+$", "", q)
    return next((op for op, pattern in (("off", OFF), ("on", ON), ("sleep", SLEEP)) if re.fullmatch(pattern, q)), None)


def agreed(heard, fold):
    return bool(re.fullmatch(YES, re.sub(r"^((hey )?(mavis|marvis) )", "", fold(heard))))


class LastInput(ctypes.Structure):
    _fields_ = [("size", wintypes.UINT), ("tick", wintypes.DWORD)]


class Reason(ctypes.Structure):
    _fields_ = [("version", wintypes.ULONG), ("flags", wintypes.DWORD), ("text", wintypes.LPWSTR), ("pad", c_void_p * 3)]


def last_input():
    got = LastInput(ctypes.sizeof(LastInput))
    ctypes.windll.user32.GetLastInputInfo(byref(got))
    return got.tick


def keep_awake():
    """Xin Windows đừng cho máy ngủ khi màn hình tắt. Trả về hàm thôi xin."""
    kernel = ctypes.WinDLL("kernel32")
    kernel.PowerCreateRequest.restype = c_void_p
    request = c_void_p(kernel.PowerCreateRequest(byref(Reason(0, 1, "Mavis vẫn nghe khi màn hình tắt"))))
    for kind in (1, 3):  # giữ máy thức, giữ chương trình chạy
        if not kernel.PowerSetRequest(request, kind):
            print("[màn hình] Windows không cho giữ máy thức, loại", kind, flush=True)
    return lambda: kernel.CloseHandle(request)


def screens_off():
    """Tắt mọi màn hình, máy vẫn chạy. Chạm chuột hay phím là sáng lại."""
    release = keep_awake()
    time.sleep(0.5)
    before, end = last_input(), time.time() + HOLD
    ctypes.windll.user32.PostMessageW(c_void_p(0xFFFF), 0x0112, c_void_p(0xF170), c_void_p(2))

    def wait():
        while last_input() == before and time.time() < end:
            time.sleep(2)
        release()
    threading.Thread(target=wait, daemon=True).start()


def screens_on():
    """Nhích chuột một điểm rồi trả lại chỗ cũ, Windows coi như có người dùng máy."""
    for step in (1, -1):
        ctypes.windll.user32.mouse_event(1, step, 0, 0, 0)


def sleep():
    if not ctypes.WinDLL("powrprof").SetSuspendState(False, False, False):
        raise OSError("Windows không cho máy ngủ")
