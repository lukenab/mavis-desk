"""Mở YouTube, mở một bài, chuyển bài, dừng và phát tiếp bằng giọng nói.
Mở bằng Chrome. Dừng, chuyển bài đi qua bảng điều khiển phát nhạc của Windows, nên trình phát nào hiện ở đó cũng được."""
import base64
import json
import os
import queue
import re
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import webbrowser

import pc

HOME = "https://www.youtube.com/"
WHO = r"(tui|toi|minh|em)"
POLITE = rf"(hey|hi|ok|okay|mavis|marvis|oi|please|can you|could you|would you|hay|lam on|giup {WHO}|nho ban)"
TAIL = rf"(di|nhe|nha|nao|a|voi|(len|ngay)( di| nhe| nha)?|giup|giup {WHO}|giup {WHO} voi|cho {WHO}|cho {WHO} nghe|please|sir|now|for me|mavis)"
TUBE = r"\b(you|yu|du|diu|dieu|iu|u|yo|io) ?(tube|tub|tup|tu be|tiup|dup|dung|duc|top)\b"  # Whisper viết "du dụng", "du túp"
SONG = r"(bai hat|bai nhac|ca khuc|bai nay|video nay|bai|nhac|video)"
TUNE = r"(the |this )?(music|song|track|video|youtube)"

OPEN = r"(mo|moi|bat|vao|open|open up|launch|start|go to)( (app|ung dung|trang|trang web|web))? youtube( ra)?( (tren|bang|on|in|with) (google )?chrome)?"
NEXT = (rf"(chuyen|qua|doi|sang|bo qua)( sang| qua)? {SONG}( (tiep|tiep theo|khac|ke|ke tiep|sau|moi))?"
        rf"|((mo|bat|phat|choi) )?{SONG} (tiep|tiep theo|khac|ke tiep|sau)"
        r"|(play |skip to )?(the )?next( song| track| one| video)?|skip( it| this| (this |the )?(song|track|video))?|(change|switch) (the )?(song|music|track)")
BACK = (rf"((mo|bat|phat|quay|chuyen|ve|tro)( lai| ve| sang| qua)* )?{SONG} (truoc|truoc do|vua roi)"
        r"|(play |go back to )?(the )?(previous|last) (song|track|one|video)")
PAUSE = (rf"(tam dung|dung|ngung)( lai| phat)?( {SONG}| youtube)?( lai)?|tat ({SONG}|youtube)"
         rf"|(pause|stop)( it| playing| {TUNE})?|(turn off|stop playing) {TUNE}")
RESUME = (rf"(phat|choi|nghe) (tiep|lai)( {SONG})?|(mo|bat|phat) (lai|tiep) {SONG}|(mo|bat|phat) {SONG} lai|tiep tuc (phat|nghe|choi)( {SONG})?|tiep tuc {SONG}"
          rf"|(resume|unpause)( it| playing| {TUNE})?|(continue|keep) playing( {TUNE})?|continue {TUNE}")
# Phần đầu câu "mở bài ...", phần còn lại là tên bài. "Mở bài tập" là chuyện khác.
PLAY = (rf"((mo|bat|phat|choi|tim|cho {WHO} nghe|{WHO} muon nghe|nghe)( cho {WHO})?( nghe)? (bai hat|bai nhac|ca khuc|bai|nhac)( co ten la| ten la| ten)?"
        r"|(i want to (hear|listen to) |let s (hear|listen to) |play )(me )?(the song |a song called |song |some )?)")
VERB = r"(mo|bat|phat|tim|choi|play|search|search for|find)"
NOT_SONG = r"(tap|giang|thi|kiem tra|viet|hoc|lam|bao cao|thuyet trinh|dang|post)\b"
ANY = {"", "music", "song", "a song", "songs", "something", "nhac", "gi do"}


def understand(heard, fold):
    """(việc, tên bài) hoặc None. Việc: open, play, next, previous, pause, resume."""
    words = re.sub(r"[“”\"]", "", heard).split()
    while words and (n := ends(words, POLITE, fold, first=True)):
        words = words[n:]
    bare = list(words)
    while bare and (n := ends(bare, TAIL, fold, first=False)):
        bare = bare[:-n]
    q = re.sub(TUBE, "youtube", fold(" ".join(bare)))
    for op, pattern in (("open", OPEN), ("next", NEXT), ("previous", BACK), ("pause", PAUSE), ("resume", RESUME)):
        if re.fullmatch(pattern, q):
            return op, ""
    n, tube = ends(words, PLAY, fold, first=True), ends(bare, rf"(o |tren |on |from )?youtube", fold, first=False)
    if not n and tube:
        n = ends(words, VERB, fold, first=True)
    if not n:
        return None
    rest = bare[n:-tube] if tube else words[n:]
    if not tube and (k := ends(rest, TAIL, fold, first=False)):  # chỉ bỏ một lần: "Đi về nhà đi" là bài "Đi về nhà"
        rest = rest[:-k]
    name = " ".join(rest).strip(" ,.!?…")
    if re.match(NOT_SONG, fold(name)) and fold(words[n - 1]) == "bai":
        return None
    if fold(name) in ANY:
        return "play", ""
    return "play", f"nhạc {name}" if fold(words[n - 1]) == "nhac" else name


def ends(words, pattern, fold, first):
    """Số chữ ở đầu (first) hoặc cuối câu khớp pattern, lấy đoạn dài nhất; 0 nếu không có."""
    for n in range(min(len(words), 7), 0, -1):
        part = fold(" ".join(words[:n] if first else words[-n:]))
        if re.fullmatch(pattern.strip(), re.sub(TUBE, "youtube", part)) or re.fullmatch(pattern, part + " "):
            return n
    return 0


def order(text):
    """Haiku hiểu câu nói là việc về nhạc: "PLAY Sơn Tùng M-TP Lạc Trôi", "MUSIC next" -> như understand()."""
    text = text.strip()
    if m := re.fullmatch(r"MUSIC (open|next|previous|pause|resume)\.?", text):
        return m[1], ""
    m = re.fullmatch(r"PLAY (\S.{0,99})", text)
    return ("play", m[1].strip(" .")) if m else None


def search(name):
    """(địa chỉ mở, tên bài) của video đầu tiên YouTube tìm ra, None nếu không có."""
    ask = urllib.request.Request(f"{HOME}results?" + urllib.parse.urlencode(dict(search_query=name)),
                                 headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "vi"})
    with urllib.request.urlopen(ask, timeout=8) as r:
        return first_video(r.read().decode("utf-8", "replace"))


def first_video(page):
    for m in re.finditer(r'"videoRenderer":(?=\{"videoId":"([\w-]{11})")', page):
        try:
            video = json.JSONDecoder().raw_decode(page, m.end())[0]
            title = "".join(run["text"] for run in video["title"]["runs"])
        except (ValueError, KeyError, TypeError):
            continue
        return f"{HOME}watch?v={m[1]}&list=RD{m[1]}", title  # list=RD...: danh sách bài tương tự, để nghe tiếp và chuyển bài được
    return None


def short(title):
    """"LẠC TRÔI | OFFICIAL MUSIC VIDEO | SƠN TÙNG M-TP" -> "Lạc Trôi", để đọc cho gọn."""
    name = re.sub(r"\s*[(\[【‹][^)\]】›]*[)\]】›]", "", title)
    name = re.split(r"\s*[|｜•]\s*|\s+//\s+", name)[0]
    name = re.sub(r"\b(official|music video|lyrics?( video)?|audio|m/?v|4k|hd|video)\b", "", name, flags=re.I)
    name = " ".join(name.split()).strip(" -–,.:")
    name = name or title.strip()
    name = name.title() if name.isupper() and len(name) > 4 else name
    return name if len(name) <= 60 else name[:60].rsplit(" ", 1)[0]


def chrome():
    import winreg
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            path = winreg.QueryValue(root, r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe").strip('"')
            if os.path.exists(path):
                return path
        except OSError:
            pass
    return None


def show(url=HOME, title="YouTube"):
    """Mở tab mới rồi đưa Chrome lên trước các cửa sổ khác để cậu nhìn thấy."""
    exe = chrome()
    if not exe:
        return webbrowser.open(url)
    subprocess.Popen([exe, url], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    end = time.time() + 6
    while time.time() < end:  # chờ tab mới hiện tên bài, để không đưa nhầm cửa sổ Chrome khác lên
        time.sleep(0.3)
        if found := [h for h, text in pc.windows("chrome.exe") if title[:30] in text]:
            break
    else:
        found = [h for h, _ in pc.windows("chrome.exe")]
    if not found or not (pc.bring_up(found[0]) or pc.bring_up(found[0])):
        print("[nhạc] không đưa được Chrome lên trước", flush=True)


# Mỗi dòng in ra là một trình phát đã nhận lệnh. MAVIS_IDS: chỉ làm với các trình phát này, trống thì tự chọn.
CONTROL = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$as = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Wait-Op($o, $t) { $k = $as.MakeGenericMethod($t).Invoke($null, @($o)); if (-not $k.Wait(3000)) { throw 'qua lau' }; $k.Result }
$M = [Windows.Media.Control.GlobalSystemMediaTransportControlsSessionManager, Windows.Media.Control, ContentType = WindowsRuntime]
$manager = Wait-Op ($M::RequestAsync()) $M
$all = @($manager.GetSessions())
$on = @($all | Where-Object { "$($_.GetPlaybackInfo().PlaybackStatus)" -eq 'Playing' })
$ids = @("$env:MAVIS_IDS" -split '\|' | Where-Object { $_ })
$op = $env:MAVIS_OP
if ($op -eq 'hold') { $use = $on }
elseif ($ids) { $use = @($all | Where-Object { $ids -contains $_.SourceAppUserModelId }) }
elseif ($on) { $use = @($on[0]) }
else { $use = @($manager.GetCurrentSession() | Where-Object { $_ }) }
foreach ($s in $use) {
  $done = switch ($op) {
    'hold' { Wait-Op ($s.TryPauseAsync()) ([bool]) }
    'pause' { Wait-Op ($s.TryPauseAsync()) ([bool]) }
    'resume' { Wait-Op ($s.TryPlayAsync()) ([bool]) }
    'next' { Wait-Op ($s.TrySkipNextAsync()) ([bool]) }
    'previous' { Wait-Op ($s.TrySkipPreviousAsync()) ([bool]) }
    'look' { $true }
  }
  if ($done) { $s.SourceAppUserModelId }
}
"""


def control(op, ids=()):
    """Trả về tên các trình phát đã nhận lệnh."""
    script = base64.b64encode(CONTROL.encode("utf-16-le")).decode()
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-OutputFormat", "Text", "-EncodedCommand", script],
                       stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", errors="replace", timeout=10, env=dict(os.environ, MAVIS_OP=op, MAVIS_IDS="|".join(ids)),
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.stderr.strip():
        raise OSError("bảng điều khiển phát nhạc: " + " ".join(r.stderr.split())[:200])
    return [line for line in r.stdout.splitlines() if line.strip()]


class Player:
    """Tạm dừng nhạc trong lúc nói chuyện, xong thì phát lại hoặc làm việc cậu vừa nhờ. Mọi lệnh chạy lần lượt ở luồng riêng."""

    def __init__(self):
        self.held, self.holding, self.then, self.jobs = [], False, None, queue.Queue()
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            job = self.jobs.get()
            try:
                job()
            except Exception as e:
                print("[nhạc]", e, flush=True)

    def hold(self):
        """Dừng những gì đang phát để nghe cậu cho rõ."""
        self.holding = True

        def work():
            self.held += [i for i in control("hold") if i not in self.held]
        self.jobs.put(work)

    def keep_quiet(self):
        """Cậu bảo dừng: không tự phát lại nữa."""
        self.jobs.put(self.held.clear)

    def release(self):
        """Nói chuyện xong: làm việc đang hẹn, không thì phát lại thứ đã dừng."""
        then, self.then, self.holding = self.then, None, False

        def work():
            ids, self.held = self.held, []
            if then:
                then(ids)
            elif ids:
                control("resume", ids)
        self.jobs.put(work)
