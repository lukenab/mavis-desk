import json
import socket
import ssl
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import mavis
import wifi

PAIR = {"id": "00112233aabbccdd", "key": "ab" * 32, "ip": ""}


class Board:
    """Board giả: cùng kiểu mã hóa với src/net.cpp, trả lời PING và dội lại phần còn lại."""

    def __init__(self, key=PAIR["key"]):
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.maximum_version = ssl.TLSVersion.TLSv1_2
        ctx.set_ciphers(wifi.CIPHER)
        ctx.set_psk_server_callback(lambda who: bytes.fromhex(key) if who == PAIR["id"] else b"")
        self.door = socket.create_server(("127.0.0.1", 0))
        self.port, self.ctx, self.shaken = self.door.getsockname()[1], ctx, 0
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            try:
                raw, _ = self.door.accept()
            except OSError:
                return
            try:
                with self.ctx.wrap_socket(raw, server_side=True) as s:
                    self.shaken += 1
                    while data := s.recv(65536):
                        s.sendall(b"HELLO mavis-desk 1\n" if data == b"PING\n" else data)
            except OSError:
                pass


@unittest.skipUnless(wifi.READY, "cần Python 3.13 trở lên")
class Wireless(unittest.TestCase):
    def setUp(self):
        self.board = Board()
        self.addCleanup(self.board.door.close)
        p = mock.patch.object(wifi, "PORT", self.board.port)
        p.start()
        self.addCleanup(p.stop)

    def test_talks_like_a_serial_port(self):
        b = wifi.connect(PAIR, "127.0.0.1")
        self.addCleanup(b.close)
        self.assertEqual(b.in_waiting, 0)
        self.assertEqual(b.read(1), b"")
        big = bytes(range(256)) * 130  # dài hơn một giây mic
        b.write(big)
        got, end = b"", time.time() + 5
        while len(got) < len(big) and time.time() < end:
            got += b.read(max(1, b.in_waiting))
        self.assertEqual(got, big)
        self.assertTrue(mavis.greet(b, 3))

    def test_wrong_key_is_refused(self):
        with self.assertRaises(OSError):
            wifi.connect({**PAIR, "key": "cd" * 32}, "127.0.0.1")
        with self.assertRaises(OSError):
            wifi.connect({**PAIR, "id": "ffff"}, "127.0.0.1")
        self.assertEqual(self.board.shaken, 0)

    def test_closed_link_is_an_os_error(self):
        b = wifi.connect(PAIR, "127.0.0.1")
        b.sock.shutdown(socket.SHUT_RDWR)
        with self.assertRaises(OSError):
            for _ in range(50):
                b.in_waiting
                time.sleep(0.02)
        b.close()


class Pairing(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        p = mock.patch.object(wifi, "FILE", Path(folder.name) / "wifi.key")
        p.start()
        self.addCleanup(p.stop)

    def test_key_is_made_once_and_kept_encrypted(self):
        self.assertIsNone(wifi.load())
        line = wifi.pair_line()
        self.assertRegex(line, rb"^KEY\t[0-9a-f]{16}\t[0-9a-f]{64}\n$")
        self.assertEqual(wifi.pair_line(), line)
        self.assertNotIn(line.split()[2], wifi.FILE.read_bytes())

    def test_only_local_addresses(self):
        self.assertEqual(wifi.local_ip("192.168.1.7"), "192.168.1.7")
        for bad in ("8.8.8.8", "0.0.0.0", "nha.local", ""):
            self.assertEqual(wifi.local_ip(bad), "")

    def test_discover(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        self.addCleanup(s.close)

        def answer():
            data, peer = s.recvfrom(64)
            s.sendto(data.replace(b"?", b"!", 1), peer)
        threading.Thread(target=answer, daemon=True).start()
        with mock.patch.object(wifi, "FIND_PORT", s.getsockname()[1]):
            self.assertEqual(wifi.discover(PAIR, 2, "127.0.0.1"), "127.0.0.1")
            self.assertEqual(wifi.discover({**PAIR, "id": "x"}, 0.1, "127.0.0.1"), "")

    def test_find_remembers_where_the_board_is(self):
        wifi.save(PAIR)
        with mock.patch.object(wifi, "READY", True), mock.patch.object(wifi, "discover", return_value="192.168.1.9") as ask, \
                mock.patch.object(wifi, "connect", side_effect=lambda p, ip: ip):
            self.assertEqual(wifi.find(), "192.168.1.9")
            self.assertEqual(wifi.find(), "192.168.1.9")
        self.assertEqual(ask.call_count, 1)

    def test_usb_comes_first(self):
        with mock.patch.object(mavis, "find_usb", return_value="dây"), mock.patch.object(wifi, "find") as air:
            self.assertEqual(mavis.find_board(), "dây")
            air.assert_not_called()
        with mock.patch.object(mavis, "find_usb", return_value=None), mock.patch.object(wifi, "find", return_value=None) as air:
            self.assertIsNone(mavis.find_board())
            self.assertIsNone(mavis.find_board("COM5"))  # đã chỉ định cổng thì không tìm Wi-Fi
            self.assertEqual(air.call_count, 1)


if __name__ == "__main__":
    unittest.main()
