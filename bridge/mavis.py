"""Cầu nối Claude Code -> màn hình ESP32 (ES3C28P) qua cáp USB hoặc Wi-Fi (wifi.py).

Chỉ ĐỌC dữ liệu trên máy, không sửa cấu hình Claude. Lịch thì đọc từ Nexus (nexus.py). Chỉ hai thứ được gửi ra mạng:
câu trả lời đem đọc thành tiếng (speech.py) và câu hỏi ngoài danh sách (brain.py, kèm phần trí nhớ hoặc lịch liên quan). Dữ liệu trên màn hình:
  - Hạn mức:   claude -p "/usage"  (lệnh nội bộ, không gọi model, 0 token)
  - Công việc: ~/.claude/sessions/*.json và phần cuối nhật ký phiên trong ~/.claude/projects

Chạy:      python bridge/mavis.py
Xem thử:   python bridge/mavis.py --dry-run
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from datetime import datetime, timedelta
from pathlib import Path

import psutil

import english
import wifi

CLAUDE_DIR = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
WORK = Path(tempfile.gettempdir()) / "mavis-desk"  # thư mục trống để chạy lệnh claude của chính cầu nối
IDLE, BUSY, WAITING = 0, 1, 2
MAX_SESSIONS = 4
MAX_AGENTS = 3      # số trợ lý phụ hiện chi tiết cho mỗi phiên
AGENT_SILENT = 600  # giây; trợ lý phụ im lâu hơn thế coi như đã dừng (bị tắt ngang)
TAIL_BYTES = 8 * 1024 * 1024  # đủ dài để còn thấy danh sách bước của việc đang làm
BOARD_SILENT = 6    # giây; board trả lời LANG mỗi giây, im lâu hơn thế là cổng USB bị kẹt một chiều, phải mở lại
HELLO_WITHIN = 600  # giây; quá chừng này sau khi bật laptop thì thôi, không chào nữa
SLEPT = 600         # giây; vòng lặp đứng lâu hơn thế là laptop vừa ngủ dậy
MIN_BUSY_FOR_DONE = 10  # giây; việc ngắn hơn thì không cần báo xong
WINDOWS = {"five": 5 * 3600, "week": 7 * 86400}  # độ dài mỗi chu kỳ hạn mức, giây
COMMAND_LIMIT = 600   # giây; lệnh nền chạy lâu hơn thế mà không in gì mới thì coi như dịch vụ, không phải việc đang dở
COMMAND_QUIET = 120
SETTLE = 5            # giây; việc nền vừa xong thì chờ phiên chính đọc kết quả rồi mới tính là rảnh
SERVER = re.compile(r"\b(run (dev|start|serve|watch|preview)|(npm|yarn|pnpm) (dev|start)|next (dev|start)|vite( |$)(?!build)"
                    r"|http\.server|uvicorn|gunicorn|nodemon|runserver|flask run|spring-boot:run|ngrok|tail -f)|--watch\b", re.I)
MONTHS = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


def kill_tree(p):
    """claude chạy qua một lớp .cmd nên phải tắt cả tiến trình con."""
    try:
        for c in psutil.Process(p.pid).children(recursive=True):
            c.kill()
    except psutil.Error:
        pass
    p.kill()
    p.wait()


def clean(text, limit):
    """Một dòng, dạng NFC, chỉ giữ ký tự mà font trên màn hình có."""
    text = unicodedata.normalize("NFC", str(text or ""))
    text = "".join(c for c in " ".join(text.split()) if 32 <= ord(c) < 127 or c in "·…–—“”‘’→×°"
                   or (c.isalpha() and (ord(c) < 0x1B1 or 0x1EA0 <= ord(c) <= 0x1EF9)))
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


# ---------------------------------------------------------------- hạn mức

def parse_reset(text, now):
    """'Dec 29, 3:30pm' | 'Jan 5, 2027, 11am' | '3:30pm' (giờ máy) -> epoch, hoặc 0."""
    m = re.search(r"(?:([A-Za-z]{3})[a-z]*\s+(\d{1,2})(?:,?\s+(\d{4}))?(?:,?\s+at|,)?\s+)?\b(\d{1,2})(?::(\d{2}))?\s*([ap]m)", text, re.I)
    if not m:
        return 0
    mon, day, year, hour, minute, ap = m.groups()
    hour = int(hour) % 12 + (12 if ap.lower() == "pm" else 0)
    t = now.replace(hour=hour, minute=int(minute or 0), second=0, microsecond=0)
    if mon:
        if mon.lower() not in MONTHS:
            return 0
        t = t.replace(year=int(year or t.year), month=MONTHS[mon.lower()], day=int(day))
        if not year and t < now - timedelta(days=180):  # qua năm mới
            t = t.replace(year=t.year + 1)
    elif t < now:
        t += timedelta(days=1)
    return int(t.timestamp())


def parse_usage(text, now=None):
    """Trả về {'five': (phần trăm, reset), 'week': (...)}; -1 nghĩa là không có số liệu."""
    now = now or datetime.now()
    out = {"five": (-1, 0), "week": (-1, 0)}
    for line in text.splitlines():
        m = re.match(r"\s*Current (session|week \(all models\))\s*:\s*(\d+(?:\.\d+)?)% used(.*)", line, re.I)
        if m:
            key = "five" if m[1].lower() == "session" else "week"
            out[key] = (min(100, round(float(m[2]))), parse_reset(m[3], now))
    return out


def forecast(pct, reset, window, at):
    """Kéo dài tốc độ trung bình từ đầu chu kỳ -> (lúc hết, % lúc làm mới).
    Lúc hết: epoch; 0 = đủ dùng tới khi làm mới; -1 = chưa đủ số liệu."""
    elapsed = at - (reset - window)
    if pct < 0 or not reset or at >= reset or elapsed < window * 0.05:
        return -1, 0
    if pct >= 100:
        return int(at), 100
    if pct == 0:
        return 0, 0
    eta = at + (100 - pct) * elapsed / pct
    if eta < reset:
        return int(eta), 100
    return 0, min(100, round(pct * window / elapsed))


def span(sec):
    """Giống span() trong src/ui.cpp: 1n20g, 1g30, 25p"""
    m = int(sec) // 60
    if m >= 1440:
        return f"{m // 1440}n{m % 1440 // 60}g"
    return f"{m // 60}g{m % 60:02}" if m >= 60 else f"{m}p"


def eta_text(eta, at):
    """Giống etaText() trong src/ui.cpp: 14:17 nếu trong ngày, T5 12g nếu ngày khác."""
    t = datetime.fromtimestamp(eta)
    if t.date() == datetime.fromtimestamp(at).date():
        return f"{t:%H:%M}"
    return f'{["T2", "T3", "T4", "T5", "T6", "T7", "CN"][t.weekday()]} {t.hour}g'


class UsagePoller(threading.Thread):
    def __init__(self, interval):
        super().__init__(daemon=True)
        self.interval, self.wake = interval, threading.Event()
        self.value, self.fetched, self.error, self.child = None, 0, "", None

    def refresh(self):
        self.wake.set()

    def fetch(self):
        exe = shutil.which("claude")
        if not exe:
            raise RuntimeError("không tìm thấy lệnh claude")
        cmd = [exe, "-p", "/usage", "--output-format", "json", "--strict-mcp-config", "--tools", "",
               "--no-session-persistence"]
        WORK.mkdir(exist_ok=True)
        p = subprocess.Popen(cmd, cwd=WORK, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            raw, err = p.communicate(timeout=45)
        except subprocess.TimeoutExpired:
            kill_tree(p)
            raise RuntimeError("lệnh /usage quá 45 giây")
        try:
            d = json.loads(raw.decode("utf-8"))
        except ValueError:
            raise RuntimeError("claude trả về lỗi: " + err.decode("utf-8", "replace")[:200])
        # Chốt an toàn: nếu phiên bản nào đó coi /usage là câu hỏi thì dừng hẳn, tránh đốt hạn mức.
        if d.get("num_turns") or d.get("total_cost_usd"):
            raise PermissionError("/usage đã gọi model, ngừng đọc hạn mức")
        u = parse_usage(d.get("result") or "")
        if u["five"][0] < 0 and u["week"][0] < 0:
            raise RuntimeError("không đọc được số liệu từ /usage")
        return u

    def run(self):
        while True:
            self.wake.clear()
            try:
                self.value, self.fetched, self.error = self.fetch(), time.time(), ""
            except PermissionError as e:
                self.error = str(e)
                print("[hạn mức]", e, flush=True)
                return
            except Exception as e:
                self.error = str(e)
                print("[hạn mức]", e, flush=True)
            self.wake.wait(self.interval)
            time.sleep(1)


# ---------------------------------------------------------------- công việc

def describe(name, inp):
    """Tên công cụ + tham số -> câu ngắn tiếng Việt."""
    inp = inp if isinstance(inp, dict) else {}
    path = str(inp.get("file_path") or inp.get("notebook_path") or "")
    base = re.split(r"[\\/]", path)[-1]
    if name in ("Edit", "Write", "NotebookEdit"):
        return ("Viết " if name == "Write" else "Sửa ") + base
    if name == "Read":
        return "Đọc " + base
    if name in ("Bash", "PowerShell"):
        return "Chạy lệnh: " + str(inp.get("description") or inp.get("command") or "")
    if name in ("Grep", "Glob"):
        return "Tìm " + str(inp.get("pattern") or "")
    if name in ("WebSearch", "WebFetch"):
        return "Tra web: " + str(inp.get("query") or inp.get("url") or "")
    if name in ("Agent", "Task"):
        return "Giao trợ lý phụ: " + str(inp.get("description") or "")
    if name == "Skill":
        return "Dùng kỹ năng " + str(inp.get("skill") or "")
    if name == "AskUserQuestion":
        return "Đang hỏi cậu một câu"
    if name == "ExitPlanMode":
        return "Chờ cậu duyệt kế hoạch"
    if name.startswith("mcp__"):
        return "Dùng " + name.split("__")[-1].replace("_", " ")
    return "Dùng " + name


def pretty_model(m):
    m = re.sub(r"\[.*?\]|-\d{8}$", "", m or "").removeprefix("claude-")
    parts = m.split("-")
    return (parts[0].capitalize() + " " + ".".join(parts[1:])).strip() if parts[0].isalpha() else m


class Transcript:
    """Đọc dần phần đuôi nhật ký (file có thể gần 100 MB)."""

    def __init__(self, path, sidechain=False):
        self.path, self.buf, self.sidechain, self.ended = path, b"", sidechain, False
        self.pos = max(0, path.stat().st_size - TAIL_BYTES)
        self.skip_first = self.pos > 0
        self.activity, self.model, self.plan, self.pending = "", "", [], {}
        self.commands, self.background = {}, {}  # lệnh đã gọi theo tool_use_id; lệnh nền đang chạy theo task id

    def poll(self):
        size = self.path.stat().st_size
        if size < self.pos:
            self.pos, self.buf = 0, b""
        if size == self.pos:
            return
        with open(self.path, "rb") as f:
            f.seek(self.pos)
            data = f.read(size - self.pos)
        self.pos += len(data)
        *lines, self.buf = (self.buf + data).split(b"\n")
        if self.skip_first and lines:
            lines, self.skip_first = lines[1:], False
        for line in lines:
            try:
                self.feed(json.loads(line))
            except (ValueError, AttributeError, TypeError):
                continue

    def finish_task(self, text):
        for task in re.findall(r"<task-id>([\w-]+)</task-id>", text if isinstance(text, str) else ""):
            self.background.pop(task, None)

    def start_task(self, e, content):
        info = e.get("toolUseResult")
        task = info.get("backgroundTaskId") if isinstance(info, dict) else None
        if not task:
            return
        call = next((self.commands.get(c.get("tool_use_id")) for c in content if c.get("type") == "tool_result"), None)
        name, command = call or ("", "")
        try:
            start = datetime.fromisoformat(e["timestamp"].replace("Z", "+00:00")).timestamp()
        except (KeyError, ValueError):
            start = time.time()
        self.background[task] = dict(name=name or "một lệnh", start=start, output=info.get("backgroundOutputPath"),
                                     server=bool(SERVER.search(command)))

    def running_commands(self, now, session_start):
        """Lệnh nền còn dở, bỏ qua server và những lệnh thuộc lần mở phiên trước."""
        out = []
        for c in self.background.values():
            if c["server"] or c["start"] < session_start:
                continue
            if now - c["start"] > COMMAND_LIMIT:
                try:
                    if now - os.path.getmtime(c["output"]) > COMMAND_QUIET:
                        continue
                except (OSError, TypeError):
                    continue
            out.append(c)
        return out

    def feed(self, e):
        if e.get("type") == "queue-operation" and e.get("operation") == "enqueue":
            self.finish_task(e.get("content"))
            return
        if bool(e.get("isSidechain")) != self.sidechain or e.get("type") not in ("assistant", "user"):
            return
        msg = e.get("message") or {}
        self.ended = bool(e.get("toolEndsTurn")) or msg.get("stop_reason") == "end_turn"
        content = msg.get("content")
        if e["type"] == "user":
            if isinstance(content, str):
                self.finish_task(content)
            if isinstance(content, list) and any(c.get("type") == "tool_result" for c in content):
                self.start_task(e, content)
                for c in content:
                    self.pending.pop(c.get("tool_use_id"), None)
            elif not e.get("isMeta") and not self.automated(content):
                self.activity, self.plan, self.pending = "Đang đọc yêu cầu", [], {}
            return
        if str(msg.get("model", "")).startswith("claude"):
            self.model = pretty_model(msg["model"])
        for c in content if isinstance(content, list) else []:
            kind = c.get("type")
            if kind == "thinking":
                self.activity = "Đang suy nghĩ"
            elif kind == "text":
                self.activity = "Đang viết câu trả lời"
            elif kind == "tool_use":
                name, inp = c.get("name", ""), c.get("input") or {}
                if name in ("Bash", "PowerShell"):
                    command = str(inp.get("command") or "")
                    self.commands[c.get("id")] = (str(inp.get("description") or command), command)
                elif name in ("TaskStop", "KillShell"):
                    self.background.pop(inp.get("task_id") or inp.get("shell_id"), None)
                if name == "TodoWrite":
                    self.plan = [t.get("status") for t in inp.get("todos", [])]
                elif name.endswith("__update_plan"):
                    self.update_plan(inp)
                else:
                    self.pending[c.get("id")] = name
                    self.activity = describe(name, inp)

    @staticmethod
    def automated(content):
        """Tin do hệ thống hoặc trợ lý phụ chèn vào giữa chừng, không phải yêu cầu mới của cậu."""
        if isinstance(content, list):
            content = next((c.get("text") for c in content if c.get("type") == "text"), "")
        return str(content or "").lstrip().startswith(("<", "[SYSTEM", "Another Claude session"))

    def update_plan(self, inp):
        if inp.get("items"):
            self.plan = [t.get("status") for t in inp["items"]]
            return
        for i in inp.get("done") or []:
            if 1 <= i <= len(self.plan):
                self.plan[int(i) - 1] = "completed"
        if inp.get("advance"):
            self.plan = ["completed" if s == "in_progress" else s for s in self.plan]
            if "pending" in self.plan:
                self.plan[self.plan.index("pending")] = "in_progress"
        start = inp.get("start")
        if start and 1 <= start <= len(self.plan):
            self.plan[int(start) - 1] = "in_progress"

    @property
    def step(self):
        """(bước đang làm, tổng số bước)"""
        if not self.plan:
            return 0, 0
        done = self.plan.count("completed")
        return min(len(self.plan), done + ("in_progress" in self.plan)), len(self.plan)

    @property
    def asking(self):
        return any(n in ("AskUserQuestion", "ExitPlanMode") for n in self.pending.values())


class Agents:
    """Trợ lý phụ của một phiên: <phiên>/subagents/agent-*.jsonl và .meta.json đi kèm."""

    def __init__(self, folder):
        self.folder, self.logs = folder, {}

    def running(self, now):
        out, keep = [], {}
        for f in self.folder.rglob("agent-*.jsonl"):
            try:
                st = f.stat()
                if now - st.st_mtime > AGENT_SILENT:
                    continue
                log = keep[f] = self.logs.get(f) or Transcript(f, sidechain=True)
                log.poll()
                meta_file = f.with_name(f.stem + ".meta.json")
                meta, meta_time = {}, 0
                if meta_file.exists():
                    meta, meta_time = json.loads(meta_file.read_text(encoding="utf-8")), meta_file.stat().st_mtime
            except (OSError, ValueError):
                continue  # đang được ghi dở, lần sau đọc lại
            # Trợ lý phụ có thể được gọi lại sau khi xong, nên cờ finished cũ hơn nhật ký thì không tính
            if log.ended or (meta.get("finished") and meta_time >= st.st_mtime - 5):
                continue
            out.append(dict(name=meta.get("description") or meta.get("agentType") or "Trợ lý phụ",
                            activity=log.activity or "Đang bắt đầu", start=st.st_ctime,
                            elapsed=max(0, int(now - st.st_ctime))))
        self.logs = keep
        return sorted(out, key=lambda a: a["start"])


class Sessions:
    def __init__(self, root=CLAUDE_DIR):
        self.root, self.logs, self.agents, self.worked = root, {}, {}, {}

    def running_agents(self, sid, log, now):
        if not log:
            return []
        if sid not in self.agents:
            self.agents[sid] = Agents(log.path.with_suffix("") / "subagents")
        return self.agents[sid].running(now)

    def transcript(self, sid):
        if sid not in self.logs:
            hit = next(self.root.glob(f"projects/*/{sid}.jsonl"), None)
            if not hit:
                return None
            self.logs[sid] = Transcript(hit)
        try:
            self.logs[sid].poll()
        except OSError:
            return None
        return self.logs[sid]

    def read(self):
        out, now = [], time.time()
        for f in self.root.glob("sessions/*.json"):
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue  # đang được ghi dở, lần sau đọc lại
            sid = d.get("sessionId")
            if not sid or d.get("kind") != "interactive" or not psutil.pid_exists(d.get("pid", -1)):
                continue
            if str(d.get("entrypoint", "")).startswith("sdk") or Path(d.get("cwd") or ".") == WORK:
                continue  # lệnh claude của chính cầu nối: /usage và Haiku
            log = self.transcript(sid)
            status = d.get("status")
            state = BUSY if status == "busy" else IDLE
            if status == "waiting" or d.get("waitingFor") or (state == BUSY and log and log.asking):
                state = WAITING
            agents = self.running_agents(sid, log, now)
            commands = log.running_commands(now, d.get("startedAt", 0) / 1000) if log else []
            waiting_for = ""
            if agents or commands:
                self.worked[sid] = now
            if state == IDLE and now - self.worked.get(sid, 0) < SETTLE:  # phiên chính ngồi chờ việc chạy nền
                state = BUSY
                waiting_for = ("Chờ trợ lý phụ làm xong" if agents else
                               "Chạy nền: " + commands[-1]["name"] if commands else "Đang xem kết quả")
            since = (d.get("promptedAt") if state != IDLE else None) or d.get("statusUpdatedAt") or now * 1000
            project = re.split(r"[\\/]", (d.get("cwd") or "").rstrip("\\/"))[-1]
            step, total = log.step if log else (0, 0)
            activity = (log.activity if log else "") if state != IDLE else "Đã xong, chờ việc mới"
            activity = waiting_for or activity
            if state == WAITING and not (log and log.asking):
                activity = "Chờ cậu cho phép: " + activity
            out.append(dict(id=sid[:8], state=state, elapsed=max(0, int(now - since / 1000)), since=since,
                            step=step, total=total, name=d.get("name") or project, project=project,
                            activity=activity, model=log.model if log else "", agents=agents))
        live = {s["id"] for s in out}
        self.logs = {k: v for k, v in self.logs.items() if k[:8] in live}
        self.worked = {k: v for k, v in self.worked.items() if k[:8] in live}
        self.agents = {k: v for k, v in self.agents.items() if k[:8] in live}
        out.sort(key=lambda s: ({WAITING: 0, BUSY: 1, IDLE: 2}[s["state"]], -s["since"]))
        return out


# ---------------------------------------------------------------- thông báo

JOB_DONE = "Xong việc rồi"


class Notifier:
    """So trạng thái cũ và mới -> danh sách (loại, tiêu đề, nội dung). Loại: W chờ, D xong, L hạn mức."""

    def __init__(self):
        self.prev, self.busy_since, self.level, self.warned = {}, {}, {}, {}
        self.done = []  # (lúc xong, số giây đã chạy) của việc xong ở lần sessions() vừa rồi

    def sessions(self, items, now=None):
        now, notes, self.done = now or time.time(), [], []
        for s in items:
            old, sid = self.prev.get(s["id"]), s["id"]
            if s["state"] == BUSY and old in (None, IDLE):
                self.busy_since[sid] = now
            if old is not None and old != s["state"]:
                if s["state"] == WAITING:
                    notes.append(("W", "Claude cần cậu", f'{s["name"]}: {s["activity"]}'))
                elif s["state"] == IDLE and now - self.busy_since.get(sid, now) >= MIN_BUSY_FOR_DONE:
                    notes.append(("D", JOB_DONE, s["name"]))
                    self.done.append((now, now - self.busy_since[sid]))
        self.prev = {s["id"]: s["state"] for s in items}
        return notes

    def usage(self, u, now=None):
        now, notes = now or time.time(), []
        for key, label in (("five", "5 giờ"), ("week", "tuần")):
            pct = u[key][0]
            level = 95 if pct >= 95 else 80 if pct >= 80 else 0
            old = self.level.get(key)
            if level > (old or 0):
                notes.append(("L", f"Hạn mức {label}: {pct}%", "Sắp hết, cậu nên để dành cho việc quan trọng."
                              if level == 95 else "Đã dùng nhiều, cậu để ý nhé."))
            elif old and level == 0:
                notes.append(("D", f"Hạn mức {label} đã làm mới", f"Hiện dùng {pct}%."))
            if pct >= 0:
                self.level[key] = level
            # Dự báo hết sớm: mỗi chu kỳ báo một lần, bỏ qua khi còn quá sớm hoặc chỉ lệch chút ít
            reset, window = u[key][1], WINDOWS[key]
            eta, _ = forecast(pct, reset, window, now)
            if (20 <= pct < 80 and eta > 0 and reset - eta >= window * 0.05
                    and abs(reset - self.warned.get(key, 0)) > window / 2):
                self.warned[key] = reset
                notes.append(("L", f"Hạn mức {label} sẽ hết sớm", f"Với nhịp này, {eta_text(eta, now)} là hết, "
                              f"sớm hơn giờ làm mới {span(reset - eta)}."))
        return notes


# ---------------------------------------------------------------- gói tin

def encode(kind, *fields):
    return "\t".join([kind, *map(str, fields)]) + "\n"


def plan(nexus):
    """Việc sắp tới trên Nexus: P <còn mấy việc hôm nay, -1 = chưa kết nối> rồi từng cặp <lúc> <tên>."""
    if not nexus.connected:
        return encode("P", -1)
    from nexus import lines
    today, rows = lines(nexus.tasks, datetime.now(), english.on)
    return encode("P", today, *(x for at, name in rows for x in (at, clean(name, 40))))


def frame(items, usage):
    now = time.time()
    tz = int(datetime.now().astimezone().utcoffset().total_seconds())
    msg = encode("T", int(now), tz)
    if usage.value:
        f, w = usage.value["five"], usage.value["week"]
        msg += encode("U", f[0], f[1], w[0], w[1], int(now - usage.fetched),
                      *forecast(*f, WINDOWS["five"], usage.fetched), *forecast(*w, WINDOWS["week"], usage.fetched))
    shown = items[:MAX_SESSIONS]
    # Đếm trên mọi phiên, vì board chỉ nhận MAX_SESSIONS phiên đầu
    msg += encode("B", len(shown), len(items), sum(s["state"] != IDLE for s in items),
                  sum(s["state"] == WAITING for s in items), sum(len(s["agents"]) for s in items))
    for i, s in enumerate(shown):
        msg += encode("S", i, s["id"], s["state"], s["elapsed"], s["step"], s["total"], clean(s["name"], 60),
                      clean(s["project"], 30), clean(english.activity(s["activity"]), 110), clean(s["model"], 16), len(s["agents"]))
        for a in s["agents"][:MAX_AGENTS]:
            msg += encode("A", i, a["elapsed"], clean(english.activity(a["name"]) if a["name"] == "Trợ lý phụ" else a["name"], 60),
                          clean(english.activity(a["activity"]), 60))
    return msg + encode("E")


def notice(n, spoken=False):
    """spoken: board xin máy tính nói một câu thay cho tiếng "ting"."""
    title, text = english.notice(*n[1:])
    return encode("N", n[0], clean(title, 30), clean(text, 110), int(spoken))


# ---------------------------------------------------------------- nối với board

def usb_ports():
    from serial.tools import list_ports
    return [p.device for p in list_ports.comports() if p.vid in (0x303A, 0x1A86)]


def greet(board, seconds=5):
    """Hỏi tới khi board trả lời đúng tên."""
    end, heard = time.time() + seconds, b""
    while time.time() < end:
        board.write(b"PING\n")
        part = board.read(200)
        heard = heard[-200:] + part
        if b"HELLO mavis-desk" in heard:
            return True
        if not part:
            time.sleep(0.1)
    return False


def find_usb(port=None):
    """Mở cổng và chỉ nhận đúng board đã nạp firmware mavis-desk (trả lời HELLO)."""
    import serial
    for name in [port] if port else usb_ports():
        try:
            s = serial.Serial(name, 115200, timeout=0.2, write_timeout=2)
        except serial.SerialException as e:
            print(f"[usb] không mở được {name}: {e}", flush=True)
            continue
        try:
            if greet(s):
                s.timeout = 0
                try:
                    s.write(wifi.pair_line())  # để sau này nối được qua Wi-Fi
                except RuntimeError as e:
                    print("[wifi] chưa ghép được:", e, flush=True)
                print(f"[usb] đã nối với màn hình ở {name}", flush=True)
                return s
        except serial.SerialException:
            pass
        s.close()
    return None


def find_board(port=None):
    """Dây USB trước, không có dây mới tìm trong mạng Wi-Fi."""
    if board := find_usb(port):
        return board
    board = None if port else wifi.find()
    if board is None:
        return None
    try:
        if greet(board, 8):  # vừa rút dây thì board chờ 5 giây mới chuyển sang Wi-Fi
            print("[wifi] đã nối không dây với màn hình", flush=True)
            return board
    except OSError:
        pass
    board.close()
    return None


def logged_in():
    """Lúc đăng nhập Windows. Không dùng giờ khởi động máy, vì Fast Startup giữ nguyên mốc cũ sau khi tắt máy."""
    starts, me = [], psutil.Process().username()
    for p in psutil.process_iter(["name"]):
        try:
            if (p.info["name"] or "").lower() == "explorer.exe" and p.username() == me:
                starts.append(p.create_time())
        except psutil.Error:
            pass
    return min(starts, default=0)


class Arrival:
    """Laptop vừa bật hoặc vừa thức dậy thì nhớ để chào một lần, lúc màn hình đã nối. Khởi động lại cầu nối thì không chào."""

    def __init__(self, login, now):
        self.at, self.back, self.seen = (now if now - login < HELLO_WITHIN else 0), False, now

    def look(self, now):
        """Gọi mỗi vòng lặp. Cách lần trước quá lâu nghĩa là máy đã ngủ. True: cần chào."""
        if now - self.seen > SLEPT:
            self.at, self.back = now, True
        self.seen = now
        return bool(self.at) and now - self.at < HELLO_WITHIN

    def done(self):
        self.at = 0


def single_instance():
    """Giữ khóa tới khi thoát, để hai cầu nối không tranh cổng USB. None = đã có bản khác chạy."""
    import msvcrt
    f = open(Path(tempfile.gettempdir()) / "mavis-desk.lock", "a+")
    try:
        f.seek(0)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        return f
    except OSError:
        f.close()
        return None


def main():
    if sys.stdout is None:  # chạy ẩn bằng pythonw: ghi ra file, làm mới mỗi lần chạy
        sys.stdout = sys.stderr = open(Path(__file__).with_name("mavis.log"), "w", encoding="utf-8")
    if hasattr(sys.stdout, "reconfigure"):  # terminal Windows mặc định không in được tiếng Việt
        sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="Đưa hạn mức và công việc của Claude lên màn hình ESP32")
    ap.add_argument("--port", help="ví dụ COM5; bỏ trống để tự tìm")
    ap.add_argument("--usage-interval", type=int, default=120, help="giây giữa hai lần đọc hạn mức (tối thiểu 60)")
    ap.add_argument("--dry-run", action="store_true", help="in dữ liệu ra màn hình rồi thoát, không cần board")
    args = ap.parse_args()

    sessions, notifier = Sessions(), Notifier()
    usage = UsagePoller(max(60, args.usage_interval))
    if args.dry_run:
        try:
            usage.value, usage.fetched = usage.fetch(), time.time()
        except Exception as e:
            print("[hạn mức]", e)
        print(frame(sessions.read(), usage).replace("\t", " | "))
        return

    lock = single_instance()
    if lock is None:
        sys.exit("Cầu nối đang chạy sẵn rồi, không cần mở thêm.")
    usage.start()
    from voice import Voice
    voice = Voice()
    board, seen, waiting_printed, notes = None, 0, False, []

    def tick(state={"at": 0}):  # giữ màn hình cập nhật trong lúc cậu nói
        nonlocal items
        if time.time() - state["at"] >= 1:
            state["at"], items = time.time(), sessions.read()
            board.write((frame(items, usage) + plan(voice.nexus)).encode("utf-8"))

    def air():
        return getattr(board, "wireless", False)

    items, arrival = [], Arrival(logged_in(), time.time())
    while True:
        greeting = arrival.look(time.time())
        items = sessions.read()
        notes += notifier.sessions(items)
        voice.done += notifier.done
        if usage.value and usage.fetched != seen:
            seen = usage.fetched
            notes += notifier.usage(usage.value, usage.fetched)
        # Màn hình chỉ hiện tin cuối cùng nên tin "cần cậu" xếp cuối; chưa cắm board thì giữ lại 3 tin
        notes = sorted(notes, key=lambda n: n[0] == "W")[-3:]
        if board is None:
            board = find_board(args.port)
            if board is None:
                if not waiting_printed:
                    print("[usb] chưa thấy màn hình, tui sẽ thử lại liên tục...", flush=True)
                    waiting_printed = True
                time.sleep(3)
                continue
            waiting_printed = False
            voice.attach(board)
            ports, looked = set(usb_ports()) if air() else None, time.time()
        try:
            voice.nexus.poll()
            news = "".join(notice(n, n[1] == JOB_DONE and voice.can_announce) for n in notes)
            board.write((frame(items, usage) + plan(voice.nexus) + news + "LANG\n").encode("utf-8"))
            notes = []
            if greeting and voice.hello(board, tick, arrival.back):
                arrival.done()
            voice.worker.reap()
            voice.brain.reap()
            voice.memory.tidy()
            if voice.nexus.due(mark=False):
                voice.nexus.fresh(lambda: (tick(), voice.link.lines()))  # việc vừa xong hoặc đổi giờ thì khỏi nhắc
                if tasks := voice.nexus.due():
                    voice.remind(board, tick, tasks)
            until = time.time() + 1
            while time.time() < until and not voice.again:
                voice.link.lines()
                for line in (b"LANG vi", b"LANG en"):
                    if line in voice.events:
                        voice.events.discard(line)
                        english.on = line.endswith(b"en")
                if b"REFRESH" in voice.events:
                    voice.events.discard(b"REFRESH")
                    usage.refresh()
                    voice.nexus.refresh()
                for line in [e for e in voice.events if e.startswith(b"WIFI ")]:
                    voice.events.discard(line)
                    if not air():
                        wifi.probe(line[5:].decode("ascii", "replace"))
                if b"SNOOZE" in voice.events:
                    voice.events.discard(b"SNOOZE")
                    voice.nexus.snooze()
                voice.announce(board, tick)
                voice.overhear(board, tick, lambda: (items, usage))
                time.sleep(0.03)
            while voice.again:
                voice.converse(board, tick, lambda: (items, usage))
            if air() and time.time() - looked > 3:
                looked = time.time()
                if set(usb_ports()) - ports:
                    raise OSError("vừa cắm dây USB, tui chuyển sang dùng dây")
            if time.time() - voice.link.at > BOARD_SILENT:  # màn hình vẫn chạy nhưng gọi tên và chạm đều không tới
                raise OSError(f"board im lặng từ {time.strftime('%H:%M:%S', time.localtime(voice.link.at))}, tui mở lại cổng")
        except OSError as e:  # SerialException là OSError: rút cáp, board khởi động lại
            print("[wifi]" if air() else "[usb]", "mất kết nối:", e, flush=True)
            board.close()
            board = None
            continue


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
