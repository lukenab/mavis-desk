"""Panasonic giả, không gọi mạng. Bỏ qua nếu chưa cài .climate/env."""
import sandbox  # noqa: F401 (phải đứng đầu)
import base64
import importlib.util
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

import climate

HAVE = importlib.util.find_spec("aio_panasonic_comfort_cloud") is not None


def token(seconds):
    body = base64.urlsafe_b64encode(json.dumps({"exp": time.time() + seconds}).encode()).decode().rstrip("=")
    return f"a.{body}.c"


GROUPS = {"groupList": [{"deviceList": [{"deviceGuid": "g1", "deviceName": "Phòng ngủ", "deviceType": "1", "parameters": {}}]}]}
STATUS = {"parameters": {"operate": 1, "operationMode": 2, "temperatureSet": 26, "insideTemperature": 28, "fanSpeed": 0}}


@unittest.skipUnless(HAVE, "chưa cài .climate/env")
class ClimateTest(unittest.TestCase):
    def setUp(self):
        climate.FILE.unlink(missing_ok=True)
        climate.library()
        from aio_panasonic_comfort_cloud import exceptions, panasonicauthentication as pa, panasonicsession as ps
        self.ex, self.sent, self.refreshed = exceptions, [], 0
        test = self

        async def authenticate(auth, user, password, otp=None):
            test.sent.append((user, password))
            raise exceptions.MFARequiredError("x")

        async def verify(auth, code):
            test.sent.append(code)
            auth._settings.set_token(token(3600), "refresh-secret", time.time() + 3600, "s")

        async def client_id(auth):
            auth._settings.clientId = "cid"

        async def refresh(auth):
            test.refreshed += 1
            auth._settings.set_token(token(3600), "refresh-2", time.time() + 3600, "s")

        async def get(session, url, what, code):
            return GROUPS if what == "get_groups" else STATUS

        async def post(session, *a):
            raise AssertionError("không được gửi lệnh điều khiển")
        for cls, name, f in ((pa.PanasonicAuthentication, "authenticate", authenticate), (pa.PanasonicAuthentication, "verify_mfa", verify),
                             (pa.PanasonicAuthentication, "_retrieve_client_acc", client_id), (pa.PanasonicAuthentication, "refresh_token", refresh),
                             (ps.PanasonicSession, "execute_get", get), (ps.PanasonicSession, "execute_post", post)):
            p = mock.patch.object(cls, name, f)
            p.start()
            self.addCleanup(p.stop)

    def login(self):
        climate.call(lambda c, ex: climate.login(c, ex, ("me@x.vn", "mat-khau"), lambda: "123456"), "me@x.vn", "mat-khau")

    def status(self):
        return climate.call(lambda c, ex: climate.devices(c))

    def test_login_then_read(self):
        self.login()
        self.assertEqual(self.sent, [("me@x.vn", "mat-khau"), "123456"])
        raw = climate.FILE.read_bytes()
        self.assertFalse(any(s in raw for s in (b"refresh-secret", b"mat-khau", b"me@x.vn")))
        saved = climate.speech.load_key(climate.FILE)
        self.assertIn("refresh-secret", saved)
        self.assertFalse("mat-khau" in saved or "me@x.vn" in saved)
        self.assertEqual(self.status(), [dict(name="Phòng ngủ", on=True, target=26, inside=28, mode="Cool")])
        self.assertEqual(self.refreshed, 0)

    def test_apple(self):
        from aio_panasonic_comfort_cloud import panasonicauthentication as pa

        async def new_token(auth, code, verifier):
            self.sent.append(code)
            auth._settings.set_token(token(3600), "apple-refresh", time.time() + 3600, "s")

        async def capture(http, url, prefix):
            self.assertIn("&connection=apple", url)
            return prefix + "android/com.panasonic.ACCsmart/callback?code=abc&state=x"
        with mock.patch.object(pa.PanasonicAuthentication, "_request_new_token", new_token):
            climate.call(lambda c, ex: climate.apple_login(c, ex, capture))
        self.assertEqual(self.sent, ["abc"])
        self.assertIn("apple-refresh", climate.speech.load_key(climate.FILE))
        self.assertEqual(len(self.status()), 1)

    def test_expired_token_is_renewed_and_kept(self):
        self.login()
        d = json.loads(climate.speech.load_key(climate.FILE))
        d.update(access=token(-10), expires=time.time() - 10)
        climate.speech.save_key(json.dumps(d), climate.FILE)
        self.status()
        self.status()
        self.assertEqual(self.refreshed, 1)
        self.assertIn("refresh-2", climate.speech.load_key(climate.FILE))

    def test_window_catches_the_redirect(self):
        """Edge hoặc Chrome thật, chạy ẩn, với trang giả trên máy này chuyển sang địa chỉ của ứng dụng."""
        import aiohttp

        class Page(BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(302 if self.path == "/done" else 200)
                if self.path == "/done":
                    self.send_header("Location", climate.REDIRECT + "x/callback?code=one-time")
                self.end_headers()
                self.wfile.write(b"" if self.path == "/done" else b"<script>setTimeout(()=>location='/done',1500)</script>")

            def log_message(self, *a): pass
        server = HTTPServer(("127.0.0.1", 0), Page)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)

        async def go():
            async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=1)) as http:  # cậu gõ lâu hơn giới hạn mạng vẫn được
                return await climate.login_window.capture(http, f"http://127.0.0.1:{server.server_port}/", climate.REDIRECT, 15, ["--headless=new"])
        self.assertEqual(climate.asyncio.run(go()), climate.REDIRECT + "x/callback?code=one-time")

    def test_never_logs_in_by_itself(self):
        self.assertRaises(climate.NeedLogin, self.status)
        self.assertRaises(climate.NeedLogin, climate.call, lambda c, ex: c.reauthenticate())
        self.assertEqual(self.sent, [])


class ExplainTest(unittest.TestCase):
    def test_hides_the_reply(self):
        self.assertEqual(climate.explain(RuntimeError("(get_token: Expected status code 200, received: 500: SECRET")),
                         "Panasonic báo lỗi 500 ở bước get_token.")
        self.assertNotIn("SECRET", climate.explain(RuntimeError("SECRET")))
        self.assertIn("Sai email", climate.explain(RuntimeError("(login: Expected status code 200, received: 401: Wrong email or password.")))


if __name__ == "__main__":
    unittest.main()
