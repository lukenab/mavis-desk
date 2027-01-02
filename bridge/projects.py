"""Mở một dự án (thư mục) bằng VS Code theo giọng nói. Tên có thể bị nghe nhầm nên luôn phải hỏi lại, cậu đồng ý mới mở.
Các thư mục chứa dự án nằm trong .voice/projects.json trên máy, ví dụ ["D:/Work", "D:/Study"]; mỗi thư mục con là một dự án."""
import json
import os
import re
import shutil
import subprocess
import threading
import time
from difflib import SequenceMatcher
from pathlib import Path

import apps
import pc
import speech

FILE = speech.VOICE_DIR / "projects.json"
CODE = rf"({apps.APPS['VS Code'][2]})"
KIND = r"(du an|du ang|projects?|project folder|folders?|phon do|thu muc|repo|repository|workspace|code base)"
IN = rf"(bang|trong|tren|voi|in|with|on|using|by|qua) (app |ung dung )?{CODE}"
NO = r"(khong( phai)?( cai (nay|do))?|ko|no|nope|dung( mo)?|thoi|sai( roi)?|nham( roi)?|wrong( one)?|cancel|huy|never mind|don t)"
SAME = 0.72    # giống từ mức này mới coi là tên đó
CLOSE = 0.1    # kém tên đứng đầu chưa tới mức này thì phải hỏi là cái nào
NUMBERS = {w: str(n) for n, ways in enumerate(("zero khong", "one mot", "two hai", "three ba", "four bon tu", "five nam lam", "six sau", "seven bay", "eight tam", "nine chin"))
           for w in ways.split()}


def trim(q):
    """Bỏ chữ đệm ở cuối, trừ "mavis" vì có thể là tên dự án: "Nexus-mavis"."""
    return re.sub(rf"( (?!mavis|marvis){apps.EDGE})+$", "", q)


def understand(heard, fold):
    """(tên dự án nghe được, có nói rõ là dự án không), hoặc None. Tên "" là chưa nói dự án nào."""
    q = trim(re.sub(rf"^({apps.EDGE} )+", "", fold(heard)))
    m = re.fullmatch(rf"{apps.OPEN} (?P<rest>.+)", q)
    if not m:
        return None
    rest, clear = m["rest"], False
    for pattern in (rf" {IN}$", rf"^(up )?({IN} )", rf"^{CODE} (mo )?(?={KIND})"):
        rest, n = re.subn(pattern, "", rest)
        clear = clear or bool(n)
    rest = trim(rest)
    if re.fullmatch(r"(thu muc|folders?)", rest) and not clear:
        return None  # "mở thư mục" là mở File Explorer
    for pattern in (rf"^((the|my|cac|cai) )?{KIND}\b( (ten( la)?|called|named))?", rf" {KIND}$"):
        rest, n = re.subn(pattern, "", rest)
        clear = clear or bool(n)
    return rest.strip(), clear


def order(text):
    """Haiku hiểu ra câu nghe sai: "PROJECT Nexus"."""
    m = re.fullmatch(r"PROJECT (.{1,60}?)\.?", text.strip())
    return m and m[1]


def folders():
    """Các dự án đang có, tên và đường dẫn. Đọc lại mỗi lần nên dự án mới tạo cũng thấy."""
    try:
        roots = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    found = []
    for root in map(Path, roots):
        try:
            found += [p for p in root.iterdir() if p.is_dir() and not p.name.startswith((".", "$", "__"))]
        except OSError:
            print("[dự án] không đọc được", root, flush=True)
    return found


def words(text, fold):
    q = re.sub(r"\b(hoc ky|hoc ki|ky|ki)\b", "semester", fold(text))
    return " ".join(NUMBERS.get(w, w) for w in q.split())


def match(name, among, fold, sound, least=SAME):
    """Các dự án có tên giống, giống nhất đứng trước. Trùng hẳn thì chỉ trả về đúng cái đó."""
    said, scored = words(name, fold), []
    if not said:
        return []
    for p in among:
        target = words(p.name, fold)
        if target.replace(" ", "") == said.replace(" ", ""):
            return [p]
        numbers = re.findall(r"\d+", said)
        if numbers and numbers != re.findall(r"\d+", target):
            continue  # "semester 7" không thể là Semester_6
        r = SequenceMatcher(None, sound(said), sound(target)).ratio()
        if len(said) > 3 and (f" {said} " in f" {target} "):
            r = max(r, 0.8)  # chỉ nói một phần tên: "algorithm"
        scored.append((r, p))
    scored.sort(key=lambda rp: -rp[0])
    return [p for r, p in scored if r >= least and r > scored[0][0] - CLOSE]


def refused(heard, fold):
    """"Không", "no, ...": trả về phần còn lại sau chữ không, None nếu không phải từ chối."""
    m = re.fullmatch(rf"((hey )?(mavis|marvis) )?{NO}\b ?(?P<rest>.*)", fold(heard))
    return m and re.sub(rf"^{NO} ", "", trim(m["rest"]))


def code():
    """Code.exe. Không gọi code.cmd để khỏi nháy cửa sổ dòng lệnh."""
    shim = shutil.which("code")
    spots = [Path(shim).parent.parent / "Code.exe"] if shim else []
    spots += [Path(os.environ.get(v, "")) / tail / "Code.exe" for v, tail in (("LOCALAPPDATA", "Programs/Microsoft VS Code"), ("ProgramFiles", "Microsoft VS Code"))]
    return next((p for p in spots if p.is_file()), None)


def showing(path):
    return [h for h, title in pc.windows("code.exe") if path.name in title.split(" - ")]


def open_in_code(path):
    """Cửa sổ mới, không thay dự án cậu đang làm. Đang mở sẵn thì VS Code tự dùng lại cửa sổ đó."""
    exe = code()
    if not exe or not path.is_dir():
        return False
    env = {k: v for k, v in os.environ.items() if not k.startswith(("ELECTRON_", "VSCODE_"))}
    subprocess.Popen([str(exe), "--new-window", str(path)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    threading.Thread(target=surface, args=(path,), daemon=True).start()
    return True


def surface(path):
    end = time.time() + apps.WAIT
    while time.time() < end:
        time.sleep(0.4)
        if found := showing(path):
            return pc.bring_up(found[0]) or pc.bring_up(found[0])
    print("[dự án] chưa thấy cửa sổ của", path.name, flush=True)
