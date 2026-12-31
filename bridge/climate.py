"""Máy lạnh Panasonic qua Comfort Cloud, bằng thư viện aio-panasonic-comfort-cloud trong .climate/env (không phải của Panasonic).
Không lưu mật khẩu. Phiên đăng nhập được Windows mã hóa như khóa ElevenLabs."""
import asyncio
import json
import logging
import re
import sys
from pathlib import Path

import login_window
import speech

LIBRARY = Path(__file__).resolve().parent.parent / ".climate/env/Lib/site-packages"
if str(LIBRARY) not in sys.path:
    sys.path.append(str(LIBRARY))  # để cuối, không che thư viện sẵn có của Mavis

FILE = speech.VOICE_DIR / "panasonic.key"
REDIRECT = "panasonic-iot-cfc://authglb.digital.panasonic.com/"  # ứng dụng điện thoại nhận kết quả đăng nhập ở đây
TIMEOUT = 25  # giây cho mỗi lần gọi


class NeedLogin(Exception):
    pass


def library():
    """Nạp thư viện, đổi chỗ lưu phiên sang bản mã hóa và cấm nó tự đăng nhập lại bằng mật khẩu."""
    logging.disable(logging.CRITICAL)  # log của thư viện có chép cả mã phiên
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


async def devices(client):
    await client._settings.is_ready()
    if not client._settings.has_refresh_token:
        raise NeedLogin
    if not client._settings.is_access_token_valid:
        await client.authentication.refresh_token()
    await client._get_groups()
    return [state(await client.get_device(info)) for info in client.get_devices()]


def call(work, *credentials):
    """Mở kết nối, chạy work(client, exceptions), rồi đóng mà không đăng xuất."""
    import aiohttp

    async def go():
        client_class, exceptions = library()
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT)) as http:
            return await work(client_class(*(credentials or ("", "")), http, auto_power_on=False), exceptions)
    return asyncio.run(go())
