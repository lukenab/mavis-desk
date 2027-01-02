"""Bài kiểm tra import file này trước tiên: mọi thứ ghi ra nằm ở thư mục tạm, không đụng khóa và trí nhớ thật trong .voice."""
import atexit
import os
import tempfile

_folder = tempfile.TemporaryDirectory(prefix="mavis-test-")
atexit.register(_folder.cleanup)
os.environ["MAVIS_DATA"] = _folder.name

import eye
import music
import power


def _never(*_):
    raise AssertionError("bài kiểm tra không được mở trình duyệt hay lên mạng")


music.control = lambda op, ids=(): []  # không đụng vào nhạc đang phát trên máy
eye.look = music.show = music.search = power.screens_off = power.screens_on = power.sleep = _never
