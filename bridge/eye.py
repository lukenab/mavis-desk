"""Xem màn hình máy tính khi cậu gọi tên và hỏi về nó. Ảnh chỉ nằm trong bộ nhớ, gửi tới Claude Haiku rồi bỏ, không ghi ra đĩa."""
import ctypes
import io
import re
from ctypes import byref, c_void_p, wintypes

WIDEST = 1568  # điểm ảnh; Claude thu nhỏ ảnh lớn hơn mức này
SCREEN = r"(screens?|monitors?|display|desktop)"
THING = r"(error|page|image|picture|photo|window|chart|graph|diagram|code|slide|tab|website|article|message|video)"
VAT = r"(loi|trang|hinh|hinh anh|anh|cua so|bieu do|so do|slide|doan code|code|bai viet|video|tab)"
ASK = (
    rf"\b(what|who|where|which|how|read|explain|describe|summari[sz]e|translate|look at|see|tell me)\b.*\b(on|at|see|read|explain|describe|summari[sz]e|translate|showing|about)\b.*\b{SCREEN}\b",
    rf"\b{SCREEN}\b.*\b(show|shows|showing|say|says|display|displaying)\b",
    rf"\b(what|who|explain|read|describe|summari[sz]e|translate)\b.*\bthis {THING}\b",
    r"^(what am i (looking at|seeing|watching|reading)|what (do|can) you see|what are you seeing|look at this)\b",
    r"\bman hinh\b.*\b(gi|nao|ai|sao|the nao|noi ve)\b",
    r"\b(doc|tom tat|giai thich|mo ta|xem|nhin|dich|nhan xet)\b.*\bman hinh\b",
    rf"\b{VAT} (nay|dang hien( thi)?)\b.*\b(gi|ai|nao|sao|noi ve)\b",
    rf"\b(doc|tom tat|giai thich|mo ta|dich)\b.*\b{VAT} (nay|dang hien( thi)?)\b",
    r"\b(tui|toi|minh) dang (xem|nhin|doc|mo) (cai )?gi\b",
)
NOT = r"^((hay|giup (tui|toi)) )?(tat|mo|bat|tang|giam|chinh|turn|switch|set|dim|sleep)\b|\b(brightness|bright|do sang)\b"  # lệnh chỉnh màn hình
BOTH = r"\b(both|two|all( the| my)?) (screens|monitors|displays)\b|\b(ca )?(hai|2) man hinh\b"


def understand(heard, fold):
    """None nếu không hỏi về màn hình, ngược lại: có muốn xem mọi màn hình không."""
    q = re.sub(r"^((hey|hi|ok|okay|mavis|marvis|oi|please|can you|could you) )+", "", fold(heard))
    if re.search(NOT, q) or not any(re.search(p, q) for p in ASK):
        return None
    return bool(re.search(BOTH, q))


def areas(everything):
    """Khung các màn hình; mặc định chỉ màn hình có cửa sổ đang dùng."""
    user = ctypes.windll.user32
    user.GetForegroundWindow.restype = user.MonitorFromWindow.restype = c_void_p

    class Info(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("all", wintypes.RECT), ("work", wintypes.RECT), ("flags", wintypes.DWORD)]
    found = []

    def add(screen, *_):
        found.append(screen)
        return True
    if everything:
        kind = ctypes.WINFUNCTYPE(wintypes.BOOL, c_void_p, c_void_p, c_void_p, wintypes.LPARAM)
        user.EnumDisplayMonitors(None, None, kind(add), 0)
    else:
        found.append(user.MonitorFromWindow(c_void_p(user.GetForegroundWindow()), 1))  # không có cửa sổ nào: màn hình chính
    boxes = []
    for screen in found:
        info = Info(ctypes.sizeof(Info))
        if user.GetMonitorInfoW(c_void_p(screen), byref(info)):
            boxes.append((info.all.left, info.all.top, info.all.right, info.all.bottom))
    return boxes


def look(everything=False):
    """Chụp, trả về danh sách ảnh JPEG."""
    from PIL import ImageGrab
    user, shots = ctypes.windll.user32, []
    user.SetThreadDpiAwarenessContext.restype = c_void_p
    before = user.SetThreadDpiAwarenessContext(c_void_p(-4))  # lấy đúng tọa độ khi màn hình phóng to 125%, 150%
    try:
        for box in areas(everything):
            shot, out = ImageGrab.grab(box, all_screens=True).convert("RGB"), io.BytesIO()
            shot.thumbnail((WIDEST, WIDEST))
            shot.save(out, "JPEG", quality=80)
            shots.append(out.getvalue())
    finally:
        if before:
            user.SetThreadDpiAwarenessContext(c_void_p(before))
    if not shots:
        raise OSError("không thấy màn hình nào")
    return shots
