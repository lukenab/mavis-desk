"""Âm lượng và độ sáng của máy tính này. Chỉ dùng sẵn có của Windows, không cần thư viện thêm.
Loa: Core Audio, thiết bị đang phát mặc định. Màn hình liền máy: WMI. Màn hình rời: DDC/CI qua dây cáp hình."""
import ctypes
import subprocess
import time
import uuid
from ctypes import POINTER, byref, c_float, c_int, c_void_p, c_wchar, wintypes


def guid(text):
    return (ctypes.c_byte * 16).from_buffer_copy(uuid.UUID(text).bytes_le)


def call(obj, slot, *args):
    """Gọi hàm thứ slot trong bảng hàm của một đối tượng COM. args: các cặp (kiểu, giá trị)."""
    table = ctypes.cast(obj, POINTER(POINTER(c_void_p)))[0]
    code = ctypes.WINFUNCTYPE(ctypes.c_long, c_void_p, *(t for t, _ in args))(table[slot])(obj, *(v for _, v in args))
    if code < 0:
        raise OSError(f"Windows báo lỗi {code & 0xFFFFFFFF:#x}")


class Speaker:
    """with Speaker() as s: mở loa đang dùng mặc định, vì cậu có thể vừa cắm tai nghe."""

    def __enter__(self):
        self.held = []
        ole = ctypes.windll.ole32
        ole.CoInitializeEx(None, 0)
        try:
            finder = self.hold(lambda out: ole.CoCreateInstance(
                guid("BCDE0395-E52F-467C-8E3D-C4579291692E"), None, 23, guid("A95664D2-9614-4F35-A746-DE8DB63617E6"), out))
            device = self.hold(lambda out: call(finder, 4, (c_int, 0), (c_int, 1), (c_void_p, out)))
            self.end = self.hold(lambda out: call(device, 3, (c_void_p, ctypes.addressof(guid_volume)), (wintypes.DWORD, 23),
                                                  (c_void_p, None), (c_void_p, out)))
        except BaseException:
            self.__exit__()
            raise
        return self

    def hold(self, make):
        out = c_void_p()
        make(byref(out))
        if not out:
            raise OSError("không thấy loa")
        self.held.append(out)
        return out

    def __exit__(self, *_):
        for obj in reversed(self.held):
            call(obj, 2)  # Release
        self.held = []

    def get(self):
        """(phần trăm, đang tắt tiếng)"""
        level, muted = c_float(), wintypes.BOOL()
        call(self.end, 9, (c_void_p, ctypes.addressof(level)))
        call(self.end, 15, (c_void_p, ctypes.addressof(muted)))
        return round(level.value * 100), bool(muted)

    def set(self, percent):
        call(self.end, 7, (c_float, percent / 100), (c_void_p, None))

    def mute(self, on):
        call(self.end, 14, (wintypes.BOOL, on), (c_void_p, None))


    def show(self, percent):
        """Đổi mức (0 là tắt tiếng, giữ mức cũ) và làm hiện thanh âm lượng: Windows chỉ hiện nó khi có phím âm lượng,
        nên đặt lệch một nấc phím rồi bấm phím cho về đúng mức. Phím không ăn thì vẫn đặt thẳng."""
        if not percent:
            if not self.get()[1]:
                press(KEY_MUTE)
        else:
            up = percent > KEY_STEP
            self.set(percent - KEY_STEP if up else percent + KEY_STEP)
            press(KEY_UP if up else KEY_DOWN)
        end = time.time() + 0.4
        while time.time() < end and not self.at(percent):
            time.sleep(0.02)
        if not self.at(percent):
            if percent:
                self.set(percent)
            self.mute(not percent)

    def at(self, percent):
        level, muted = self.get()
        return muted if not percent else level == percent and not muted


KEY_MUTE, KEY_DOWN, KEY_UP, KEY_STEP = 0xAD, 0xAE, 0xAF, 2  # mỗi lần bấm phím Windows đổi 2%


def press(key):
    ctypes.windll.user32.keybd_event(key, 0, 1, 0)
    ctypes.windll.user32.keybd_event(key, 0, 3, 0)


guid_volume = guid("5CDF2C82-841E-4546-9722-0CF74078229A")


class Physical(ctypes.Structure):
    _fields_ = [("handle", wintypes.HANDLE), ("name", c_wchar * 128)]


def external(change=None):
    """Độ sáng từng màn hình rời có nhận lệnh. change(mức cũ) -> mức mới, None là chỉ đọc."""
    dx, user, handles, levels = ctypes.windll.dxva2, ctypes.windll.user32, [], []
    kind = ctypes.WINFUNCTYPE(wintypes.BOOL, c_void_p, c_void_p, c_void_p, wintypes.LPARAM)
    keep = kind(lambda screen, *_: handles.append(screen) or True)
    user.EnumDisplayMonitors(None, None, keep, 0)
    for screen in handles:
        n = wintypes.DWORD()
        if not dx.GetNumberOfPhysicalMonitorsFromHMONITOR(c_void_p(screen), byref(n)) or not n.value:
            continue
        found = (Physical * n.value)()
        if not dx.GetPhysicalMonitorsFromHMONITOR(c_void_p(screen), n, found):
            continue
        for p in found:
            low, now, high = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
            h = c_void_p(p.handle)
            if dx.GetMonitorBrightness(h, byref(low), byref(now), byref(high)) and high.value > low.value:
                size = high.value - low.value
                level = round((now.value - low.value) * 100 / size)
                if change and (new := change(level)) != level:
                    if dx.SetMonitorBrightness(h, wintypes.DWORD(low.value + round(new * size / 100))):
                        level = new
                levels.append(level)
        dx.DestroyPhysicalMonitors(n, found)
    return levels


def shell(script):
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=10,
                       stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return [int(x) for x in r.stdout.split() if x.isdigit()]


READ = "(Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightness -ErrorAction Stop).CurrentBrightness"


def built_in(change=None):
    levels = shell(READ)
    if not change or not levels or (new := change(levels[0])) == levels[0]:
        return levels
    done = shell("Get-CimInstance -Namespace root/wmi -ClassName WmiMonitorBrightnessMethods -ErrorAction Stop | "
                 f"Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=[uint32]0; Brightness=[byte]{int(new)}}} -ErrorAction Stop | Out-Null; {int(new)}")
    return [new] * len(levels) if done else levels


def screens(change=None):
    """Độ sáng mọi màn hình, màn hình liền máy đứng trước."""
    return built_in(change) + external(change)


def windows(exe):
    """Các cửa sổ đang mở của một chương trình, cửa sổ dùng gần nhất đứng trước: [(cửa sổ, tiêu đề)]."""
    user, kernel, found = ctypes.windll.user32, ctypes.windll.kernel32, []

    def look(h, _):
        title, path, size, pid = ctypes.create_unicode_buffer(300), ctypes.create_unicode_buffer(600), wintypes.DWORD(600), wintypes.DWORD()
        if not user.IsWindowVisible(c_void_p(h)) or not user.GetWindowTextW(c_void_p(h), title, 300):
            return True
        user.GetWindowThreadProcessId(c_void_p(h), byref(pid))
        proc = c_void_p(kernel.OpenProcess(0x1000, False, pid))
        if proc:
            kernel.QueryFullProcessImageNameW(proc, 0, path, byref(size))
            kernel.CloseHandle(proc)
        if path.value.lower().endswith("\\" + exe):
            found.append((h, title.value))
        return True
    user.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, c_void_p, wintypes.LPARAM)(look), 0)
    return found


def bring_up(h):
    """Đưa cửa sổ lên trước. Windows chặn chương trình chạy ngầm làm việc này, nên phải mượn quyền của cửa sổ đang đứng trước."""
    user, kernel = ctypes.windll.user32, ctypes.windll.kernel32
    user.GetForegroundWindow.restype = c_void_p
    h = c_void_p(h)
    if user.IsIconic(h):
        user.ShowWindow(h, 9)  # mở lại từ thu nhỏ
    me, front = kernel.GetCurrentThreadId(), user.GetWindowThreadProcessId(c_void_p(user.GetForegroundWindow()), None)
    joined = front and front != me and user.AttachThreadInput(me, front, True)
    try:
        user.BringWindowToTop(h)
        user.SetForegroundWindow(h)
    finally:
        if joined:
            user.AttachThreadInput(me, front, False)
    return user.GetForegroundWindow() == h.value
