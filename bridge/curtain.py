"""Phủ đen mọi màn hình và hạ độ sáng xuống thấp nhất, chạy thành tiến trình riêng. Đóng lại khi cậu chạm chuột, phím, hoặc khi stdin đóng.
Không tắt hẳn màn hình: máy dùng Modern Standby ngủ luôn khi màn hình tắt, lúc đó Mavis không nghe được nữa."""
import ctypes
import sys
import threading
import time
import tkinter
from ctypes import byref, c_void_p, wintypes

import pc
from power import last_input

SETTLE = 1.5       # giây đầu chưa tính chạm
NUDGE = 15         # điểm ảnh; chuột nhích ít hơn chừng này là do rung bàn
HOLD = 3 * 3600    # giây tối đa giữ máy thức, để quên thì máy vẫn tự ngủ


def areas():
    found = []

    def add(_, __, r, ___):
        found.append((r[0].left, r[0].top, r[0].right - r[0].left, r[0].bottom - r[0].top))
        return True
    kind = ctypes.WINFUNCTYPE(wintypes.BOOL, c_void_p, c_void_p, ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)
    ctypes.windll.user32.EnumDisplayMonitors(None, None, kind(add), 0)
    return found


def cursor():
    p = wintypes.POINT()
    ctypes.windll.user32.GetCursorPos(byref(p))
    return p.x, p.y


def dim(before, closing):
    pc.screens(lambda now: before.append(now) or (now if closing.is_set() else 0))


def main():
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    closing, before = threading.Event(), []
    threading.Thread(target=lambda: (sys.stdin.read(), closing.set()), daemon=True).start()
    root = tkinter.Tk()
    root.withdraw()
    for x, y, w, h in areas():
        win = tkinter.Toplevel(root, bg="black", cursor="none")
        win.overrideredirect(True)
        win.geometry(f"{w}x{h}+{x}+{y}")
        win.attributes("-topmost", True)
    began, state = time.time(), dict(tick=last_input(), at=cursor())
    awake = ctypes.windll.kernel32.SetThreadExecutionState
    awake(0x80000003)  # giữ máy và màn hình không tự ngủ
    dimmer = threading.Thread(target=dim, args=(before, closing), daemon=True)
    dimmer.start()

    def watch():
        now, tick, at = time.time(), last_input(), cursor()
        if now - began < SETTLE:
            state.update(tick=tick, at=at)
        elif tick != state["tick"]:
            moved = max(abs(at[0] - state["at"][0]), abs(at[1] - state["at"][1]))
            if moved == 0 or moved > NUDGE:  # phím, nút chuột, hoặc đưa chuột đi hẳn
                closing.set()
            state["tick"] = tick
        if now - began > HOLD:
            awake(0x80000000)
        if closing.is_set():
            return root.destroy()
        root.after(100, watch)
    watch()
    root.mainloop()
    dimmer.join(15)
    levels = iter(before)
    pc.screens(lambda now: next(levels, now))


if __name__ == "__main__":
    main()
