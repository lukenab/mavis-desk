"""Máy lạnh Panasonic qua Comfort Cloud, bằng thư viện aio-panasonic-comfort-cloud trong .climate/env (không phải của Panasonic).
Không lưu mật khẩu. Phiên đăng nhập được Windows mã hóa như khóa ElevenLabs."""
import asyncio
import json
import logging
import re
import sys
import threading
from pathlib import Path

import login_window
import speech

LIBRARY = Path(__file__).resolve().parent.parent / ".climate/env/Lib/site-packages"
if str(LIBRARY) not in sys.path:
    sys.path.append(str(LIBRARY))  # để cuối, không che thư viện sẵn có của Mavis

FILE = speech.VOICE_DIR / "panasonic.key"
REDIRECT = "panasonic-iot-cfc://authglb.digital.panasonic.com/"  # ứng dụng điện thoại nhận kết quả đăng nhập ở đây
TIMEOUT = 25  # giây cho mỗi lần gọi
LOW, HIGH = 20, 30  # chỉ nhận trong khoảng này, vì Mavis có thể nghe sai số
ONE_AT_A_TIME = threading.Lock()  # hai lần gọi cùng lúc có thể làm hỏng phiên đang đổi mới

# Lệnh chỉ gồm các chữ này (đã bỏ dấu) và số. Có chữ lạ ("đừng", "in ten minutes") thì không làm gì.
AC = r"\b(a c|ac|air ?con(ditioner|ditioning|dition)?|(ma[yi]|mai) lan(h|g)|dieu hoa)\b"
WORDS = set("""please can could would you the my it to at of now and sir hey hi ok okay mavis marvis in is on off up a for me
turn switch put set make change start stop power temperature degrees degree celsius c what how warm hot cold cool room current currently
bat mo tat len di nhe nha cho tui toi minh giup voi do nhiet phong dang co khong chua bao nhieu may dat chinh de xuong muc o la thanh a oi
nay cai gium dum lai hien trong s""".split())
UNITS = dict(zip("one two three four five six seven eight nine".split(), range(1, 10)))
SO = dict(zip("mot hai ba bon nam sau bay tam chin".split(), range(1, 10))) | dict(tu=4, lam=5, nham=5)


def numbers(q):
    """"twenty six", "hai mươi sáu", "hai sáu" -> 26"""
    q = re.sub(r"\b(twenty|thirty)( (one|two|three|four|five|six|seven|eight|nine))?\b",
               lambda m: str((20 if m[1] == "twenty" else 30) + UNITS.get(m[3], 0)), q)
    digit = "|".join(SO)
    q = re.sub(rf"\b(hai|ba) muoi( ({digit}))?\b", lambda m: str(SO[m[1]] * 10 + SO.get(m[3], 0)), q)
    return re.sub(rf"\b(hai) ({digit})\b", lambda m: str(20 + SO[m[2]]), q)


def understand(heard, fold):
    """("on", số độ hoặc None), ("off", None), ("set", số độ), ("ask", None), hoặc None nếu không chắc."""
    q = numbers(re.sub(r"^((hey|hi|ok|okay) )?(mavis|marvis) ", "", fold(heard)))
    rest, named = re.subn(AC, " ", q)
    if not named and not re.search(r"\b(temperature|nhiet do)\b|\bhow (warm|hot|cold|cool)\b.*\broom\b", q):
        return None
    words = rest.split()
    found = [int(w) for w in words if w.isdigit()]
    if len(found) > 1 or not all(w in WORDS or w.isdigit() for w in words):
        return None
    on, off = (bool(re.search(rf"\b({w})\b", rest)) for w in ("on|bat|mo|start", "off|tat|stop"))
    if re.search(r"\b(is|what|how|khong|chua|bao nhieu|may|dang)\b", rest):
        return None if found else ("ask", None)
    if on and off or off and (found or not named) or on and not named:
        return None
    if off:
        return "off", None
    if on:
        return "on", found[0] if found else None
    return ("set", found[0]) if found else None


def unclear(heard, fold):
    """Câu rất ngắn có nhắc máy lạnh mà không rõ muốn gì thì hỏi lại."""
    q = re.sub(r"^((hey|hi|ok|okay) )?(mavis|marvis) ", "", fold(heard))
    return bool(re.search(AC, q)) and len(re.sub(AC, "x", q).split()) <= 4


def connected():
    return FILE.exists() and LIBRARY.is_dir()


async def carry_out(client, op, n):
    """Làm một lệnh, trả về câu trả lời. Chỉ nói "đã" khi Panasonic đã nhận lệnh."""
    from aio_panasonic_comfort_cloud.constants import Power
    await ready(client)
    found = client.get_devices()
    if len(found) != 1:
        return "I see no air conditioner on your account, sir." if not found else "I see more than one air conditioner, sir."
    if op == "off":
        await client.set_device(found[0], power=Power.Off)
        return "Air conditioner off, sir."
    if op == "on":
        await client.set_device(found[0], power=Power.On, **({"temperature": n} if n else {}))
        return f"Air conditioner on, at {n} degrees, sir." if n else "Air conditioner on, sir."
    now = state(await client.get_device(found[0]))
    if op == "set":
        await client.set_device(found[0], temperature=n)
        return f"Set to {n} degrees, sir." if now["on"] else f"Set to {n} degrees, sir, though it is off."
    room = f" The room is at {now['inside']:g}." if now["inside"] is not None and now["inside"] < 60 else ""  # 126: máy không đo được
    at = f"on, at {now['target']:g} degrees" if now["on"] and now["target"] is not None else "on" if now["on"] else "off"
    return f"It is {at}, sir.{room}"


def obey(op, n=None):
    """Gọi từ một luồng riêng, có thể mất vài giây."""
    if n is not None and not LOW <= n <= HIGH:
        return f"Only {LOW} to {HIGH} degrees, sir."
    with ONE_AT_A_TIME:
        return call(lambda client, _: carry_out(client, op, n))


class NeedLogin(Exception):
    pass


def library():
    """Nạp thư viện, đổi chỗ lưu phiên sang bản mã hóa và cấm nó tự đăng nhập lại bằng mật khẩu."""
    logging.getLogger("aio_panasonic_comfort_cloud").setLevel(logging.CRITICAL + 1)  # log của thư viện có chép cả mã phiên
    import aio_panasonic_comfort_cloud.panasonicsession as session
    from aio_panasonic_comfort_cloud import apiclient, exceptions
    from aio_panasonic_comfort_cloud.panasonicsettings import PanasonicSettings

    class Sealed(PanasonicSettings):
        async def _load(self):
            if not FILE.exists():
                return
            try:
                d = json.loads(speech.load_key(FILE))
            except (OSError, ValueError):
                return  # hỏng hoặc của tài khoản Windows khác: coi như chưa đăng nhập
            self._version, self._access_token = d["version"], d["access"]
            self._access_token_expires, self._refresh_token = d["expires"], d["refresh"]
            self._clientId, self._scope = d["client"], d["scope"]

        def _save(self):  # ghi ngay, để chương trình tắt sớm không làm mất phiên mới
            if self._refresh_token:
                speech.save_key(json.dumps(dict(version=self._version, access=self._access_token, expires=self._access_token_expires,
                                                refresh=self._refresh_token, client=self._clientId, scope=self._scope)), FILE)

    session.PanasonicSettings = Sealed

    class Client(apiclient.ApiClient):
        async def reauthenticate(self, otp_code=None):
            raise NeedLogin
    return Client, exceptions


def explain(e):
    """Lỗi gọn cho người đọc, không chép nội dung trả về vì có thể kèm mã phiên."""
    if isinstance(e, login_window.Closed):
        return f"Chưa đăng nhập xong: {e}."
    if isinstance(e, NeedLogin):
        return "Chưa đăng nhập, hoặc phiên đã hết hạn. Chạy lại lệnh đăng nhập."
    name, text = type(e).__name__, str(e)
    if name == "AgreementNotAcceptedError":
        return "Panasonic có điều khoản mới. Mở ứng dụng Comfort Cloud, đọc và chấp nhận rồi thử lại."
    if "Wrong email or password" in text or "invalid_user_password" in text:
        return "Sai email hoặc mật khẩu."
    if "too_many_attempts" in text:
        return "Panasonic tạm khóa vì sai nhiều lần. Đợi một lúc rồi thử lại."
    if "OTP" in text or "otp" in text:
        return "Mã xác thực không đúng hoặc đã hết hạn."
    if isinstance(e, (asyncio.TimeoutError, OSError)):
        return "Không kết nối được Panasonic. Kiểm tra mạng."
    m = re.match(r"\((\w+): Expected status code .*?, received: (\d+)", text)
    return f"Panasonic báo lỗi {m[2]} ở bước {m[1]}." if m else f"Lỗi {name}."


def state(device):
    p = device.parameters
    return dict(name=device.info.name, on=p.power.name == "On", target=p.target_temperature, inside=p.inside_temperature, mode=p.mode.name)


async def login(client, exceptions, email_password, otp):
    """email_password đã nằm trong client; otp() chỉ được gọi khi Panasonic đòi mã."""
    await client._settings.is_ready()
    client._settings._refresh_token = client._settings._access_token = None  # đăng nhập mới từ đầu
    auth = client.authentication
    try:
        await auth.authenticate(*email_password)
    except exceptions.MFARequiredError:
        await auth.verify_mfa(otp())
        await auth._retrieve_client_acc()
    await client._get_groups()


async def apple_login(client, exceptions, capture=login_window.capture):
    """Cậu tự đăng nhập Apple trong cửa sổ trình duyệt. Mavis chỉ nhận mã dùng một lần ở cuối, không thấy mật khẩu."""
    await client._settings.is_ready()
    url, verifier = client.get_browser_authorization_url()
    back = await capture(client._client, url + "&connection=apple", REDIRECT)
    client._settings._refresh_token = client._settings._access_token = None
    await client.authentication.complete_browser_authentication(back, verifier)
    await client._get_groups()


async def ready(client):
    """Mở lại phiên đã lưu và đọc danh sách máy."""
    await client._settings.is_ready()
    if not client._settings.has_refresh_token:
        raise NeedLogin
    if not client._settings.is_access_token_valid:
        await client.authentication.refresh_token()
    await client._get_groups()


async def devices(client):
    await ready(client)
    return [state(await client.get_device(info)) for info in client.get_devices()]


def call(work, *credentials):
    """Mở kết nối, chạy work(client, exceptions), rồi đóng mà không đăng xuất."""
    import aiohttp

    async def go():
        client_class, exceptions = library()
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT)) as http:
            return await work(client_class(*(credentials or ("", "")), http, auto_power_on=False), exceptions)
    return asyncio.run(go())
