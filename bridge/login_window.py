"""Mở trang đăng nhập trong một cửa sổ Edge hoặc Chrome tạm, đợi trang chuyển về địa chỉ của ứng dụng điện thoại rồi lấy địa chỉ đó.
Chỉ xem địa chỉ chuyển trang, không đọc chữ cậu gõ. Hồ sơ trình duyệt là hồ sơ tạm, đóng xong thì xóa."""
import asyncio
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

BROWSERS = [r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe", r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe",
            r"%ProgramFiles%\Google\Chrome\Application\chrome.exe", r"%LocalAppData%\Google\Chrome\Application\chrome.exe"]


class Closed(Exception):
    """Cửa sổ bị đóng, hoặc đợi quá lâu."""


def browser():
    for p in BROWSERS:
        if Path(os.path.expandvars(p)).is_file():
            return os.path.expandvars(p)
    raise Closed("không tìm thấy Edge hay Chrome")


def landed(message, prefix):
    """Địa chỉ bắt đầu bằng prefix và có code trong một tin của trình duyệt, None nếu chưa có."""
    p = message.get("params", {})
    headers = {k.lower(): v for k, v in (p.get("headers") or {}).items()}
    for url in (p.get("request", {}).get("url"), p.get("url"), p.get("documentURL"), headers.get("location")):
        if url and url.startswith(prefix) and "code=" in url:
            return url
    return None


async def capture(http, url, prefix, wait=600, extra=()):
    """http: aiohttp.ClientSession. Trả về địa chỉ cuối cùng."""
    with tempfile.TemporaryDirectory(prefix="mavis-login-", ignore_cleanup_errors=True) as profile:
        proc = subprocess.Popen([browser(), f"--user-data-dir={profile}", "--remote-debugging-port=0", "--no-first-run",
                                 "--no-default-browser-check", "--disable-sync", "--window-size=520,760", *extra, "--app=about:blank"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            end, port_file = time.time() + 20, Path(profile) / "DevToolsActivePort"
            while not port_file.exists() or "\n" not in port_file.read_text():
                if time.time() > end:
                    raise Closed("trình duyệt không mở được")
                await asyncio.sleep(0.1)
            port = port_file.read_text().split()[0]
            while True:
                async with http.get(f"http://127.0.0.1:{port}/json/list") as r:
                    pages = [t for t in await r.json(content_type=None) if t["type"] == "page"]
                if pages:
                    break
                await asyncio.sleep(0.1)
            async with http.ws_connect(pages[0]["webSocketDebuggerUrl"], max_msg_size=0) as ws:
                for i, (method, params) in enumerate((("Network.enable", {}), ("Page.enable", {}), ("Page.navigate", {"url": url})), 1):
                    await ws.send_json(dict(id=i, method=method, params=params))
                end = time.time() + wait
                while time.time() < end:
                    try:
                        m = await ws.receive(timeout=min(5, max(0.1, end - time.time())))
                    except asyncio.TimeoutError:
                        continue
                    if m.type.name != "TEXT":
                        break
                    if found := landed(json.loads(m.data), prefix):
                        await ws.send_json(dict(id=99, method="Browser.close"))
                        return found
            raise Closed("cửa sổ đăng nhập đã đóng hoặc đợi quá lâu")
        finally:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True)
            proc.wait()
            await asyncio.sleep(0.5)  # đợi trình duyệt nhả file để xóa được hồ sơ tạm
