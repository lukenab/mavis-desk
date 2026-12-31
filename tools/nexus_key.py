"""Lưu khóa kết nối Nexus (Nexus → Cài đặt → Tài khoản → Mavis → Kết nối) rồi đọc thử lịch.

python tools/nexus_key.py
"""
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bridge"))
import nexus
import speech


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    print("Dán khóa rồi bấm Enter. Chữ sẽ không hiện ra, đó là bình thường.")
    key = getpass.getpass("Khóa Nexus: ").strip()
    if not key.startswith("nxm_"):
        sys.exit("Đây không phải khóa của Mavis, khóa phải bắt đầu bằng nxm_.")
    try:
        tasks, _ = nexus.fetch(key)
    except (RuntimeError, PermissionError) as e:
        sys.exit(f"{e}\nChưa được, khóa chưa lưu.")
    speech.save_key(key, nexus.KEY_FILE)
    print(f"Xong, đọc được {len(tasks)} việc. Khóa đã lưu, Mavis sẽ dùng ngay.")


if __name__ == "__main__":
    main()
