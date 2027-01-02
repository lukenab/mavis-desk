"""Mở app trên máy tính bằng giọng nói. Hiểu ngay trên máy, 0 token. Chỉ mở app có trong danh sách, không đóng app nào."""
import ctypes
import re
import subprocess
import threading
import time
from ctypes import byref, c_void_p

import pc

# Tên đọc lên: (mã trong menu Start, tên tệp chạy, các cách gọi đã bỏ dấu kể cả cách Whisper hay nghe nhầm)
APPS = {
    "VS Code": ("Microsoft.VisualStudioCode", "code.exe",
                r"(visual studio|v ?s|vi ?(et|es|s|ech) ?|b ?s|ve ?s) ?(code|cot|cod|code s|codes|cord|cold|coat)|visual studio|vscode|code"),
    "Word": ("Microsoft.Office.WINWORD.EXE.15", "winword.exe", r"(microsoft |ms |office )?(word|words|quot|guot|uot|world|quoc|guoc)"),
    "Excel": ("Microsoft.Office.EXCEL.EXE.15", "excel.exe", r"(microsoft |ms )?(excel|ex cel|exel|e(c|t|ch|k) ?xeo?|e(c|t|ch|k) ?xen|ex sell|axel)"),
    "PowerPoint": ("Microsoft.Office.POWERPNT.EXE.15", "powerpnt.exe", r"(microsoft |ms )?(power ?(point|points|poi)|pao ?(poi|po)|pau ?(poi|po))"),
    "Notion": ("notion.id", "notion.exe", r"notions?|no ?(sion|shion|son|xon)|motion"),
    "Postman": ("com.squirrel.Postman.Postman", "postman.exe", r"post ?(man|men|mang)|pot ?man"),
    "Docker": ("Docker.DockerForWindows.Settings", "docker desktop.exe", r"(docker|doc ?co|doc ?ker|dooker|dockers|doctor)( desktop)?"),
    "Antigravity": ("electron.app.Antigravity", "antigravity.exe", r"anti ?gravity"),
    "Notepad": ("Microsoft.WindowsNotepad_8wekyb3d8bbwe!App", "notepad.exe", r"note ?pad|not ?pad|not ?pet"),
    "Zalo": ("com.vng.zalo", "zalo.exe", r"(za|gia|da|xa|ja|ra|sa|tra|ya) ?(lo|lot|low)|zalor"),
    "Discord": ("com.squirrel.Discord.Discord", "discord.exe", r"dis ?(cord|cord s|cot|co|court|cot)|dit ?co|this cord"),
    "Teams": ("MSTeams_8wekyb3d8bbwe!MSTeams", "ms-teams.exe", r"(microsoft |ms )?(teams?|tim|tem)"),
    "Outlook": ("Microsoft.OutlookForWindows_8wekyb3d8bbwe!Microsoft.OutlookforWindows", "olk.exe", r"out ?(look|luc|luk|lut)|ao ?luc"),
    "Chrome": ("Chrome", "chrome.exe", r"(google )?(chrome|crome|cho rom|co rom|ch?rom|krom)|google"),
    "Edge": ("MSEdge", "msedge.exe", r"(microsoft )?(edge|et|ech)"),
    "File Explorer": ("Microsoft.Windows.Explorer", "explorer.exe", r"(file|windows) ?explorer|explorer|(my )?files|(cua so |trinh )?(quan ly )?(thu muc|tep|file)"),
    "Claude": ("Claude_pzs8sxrjxfjjc!Claude", "claude.exe", r"claude|cloud|clau|clo|clode"),
}
EDGE = r"(hey|hi|ok|okay|mavis|marvis|oi|please|can you|could you|would you|hay|giup (tui|toi|minh)|cho (tui|toi|minh)|di|nhe|nha|a|voi|giup|gium|sir|now|ngay|for me)"
OPEN = r"(mo|moi|bat|khoi dong|chay|vao|open|open up|launch|start|run)( (app|ung dung|phan mem|the|my|trinh duyet))*"
WAIT = 12  # giây chờ cửa sổ hiện ra, VS Code và Word mở lần đầu hơi lâu


def understand(heard, fold):
    """Tên app cậu muốn mở, hoặc None."""
    q = re.sub(rf"( {EDGE})+$", "", re.sub(rf"^({EDGE} )+", "", fold(heard)))
    m = re.fullmatch(rf"{OPEN} (?P<name>.+?)( app)?( (len|ra|up))?", q)
    return m and next((app for app, (_, _, names) in APPS.items() if re.fullmatch(names, m["name"])), None)


def order(text):
    """Haiku hiểu ra câu nghe sai: "APP Zalo". Chỉ nhận app trong danh sách."""
    m = re.fullmatch(r"APP (.+?)\.?", text.strip())
    return m and next((app for app in APPS if app.lower() == m[1].lower()), None)


def installed(start_id):
    """Menu Start có app này không. Không kiểm tra trước thì Windows mở nhầm thư mục Documents."""
    item, shell, ole = c_void_p(), ctypes.windll.shell32, ctypes.windll.ole32
    ole.CoInitialize(None)
    try:
        if shell.SHParseDisplayName(ctypes.c_wchar_p("shell:AppsFolder\\" + start_id), None, byref(item), 0, None):
            return False
        ole.CoTaskMemFree(item)
        return True
    finally:
        ole.CoUninitialize()


def showing(exe):
    return [h for h, title in pc.windows(exe) if title != "Program Manager"]  # cửa sổ đó là nền desktop


def start(app):
    """"front" nếu đang mở sẵn, "new" nếu vừa mở, None nếu máy không có."""
    start_id, exe, _ = APPS[app]
    if found := showing(exe):
        if not (pc.bring_up(found[0]) or pc.bring_up(found[0])):
            print("[app] không đưa được lên trước:", app, flush=True)
        return "front"
    if not installed(start_id):
        return None
    subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + start_id], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    threading.Thread(target=surface, args=(app, exe), daemon=True).start()
    return "new"


def surface(app, exe):
    """Chờ cửa sổ mới hiện ra rồi đưa lên trước, khỏi nằm khuất sau cửa sổ khác."""
    end = time.time() + WAIT
    while time.time() < end:
        time.sleep(0.4)
        if found := showing(exe):
            return pc.bring_up(found[0]) or pc.bring_up(found[0])
    print("[app] chưa thấy cửa sổ của", app, flush=True)
