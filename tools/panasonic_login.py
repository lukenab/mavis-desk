"""Đăng nhập Comfort Cloud cho Mavis rồi đọc thử trạng thái máy lạnh. Không bật tắt gì.

python tools/panasonic_login.py           đăng nhập bằng email và mật khẩu
python tools/panasonic_login.py --apple   đăng nhập bằng Apple, trong cửa sổ trình duyệt
python tools/panasonic_login.py --status  chỉ đọc trạng thái
"""
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "bridge"))
import climate


def show(found):
    if not found:
        print("Tài khoản này chưa có máy lạnh nào. Thêm máy trong ứng dụng Comfort Cloud trước.")
    for d in found:
        print(f'{d["name"]}: {"đang bật" if d["on"] else "đang tắt"}, đặt {d["target"]} độ, trong phòng {d["inside"]} độ, chế độ {d["mode"]}')


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    try:
        if "--apple" in sys.argv:
            print("Đang mở cửa sổ đăng nhập Apple. Đăng nhập xong cửa sổ sẽ tự đóng. Có 10 phút.")
            climate.call(climate.apple_login)
            print("Đăng nhập được. Phiên đã mã hóa và lưu trên máy này.")
        elif "--status" not in sys.argv:
            email = input("Email Panasonic: ").strip()
            print("Gõ mật khẩu rồi bấm Enter. Chữ sẽ không hiện ra, đó là bình thường.")
            who = email, getpass.getpass("Mật khẩu: ")
            climate.call(lambda c, ex: climate.login(c, ex, who, lambda: input("Mã xác thực 2 bước: ").strip()), *who)
            print("Đăng nhập được. Mật khẩu không được lưu, chỉ lưu phiên đã mã hóa trên máy này.")
        show(climate.call(lambda c, ex: climate.devices(c)))
    except KeyboardInterrupt:
        sys.exit("\nĐã hủy.")
    except Exception as e:
        sys.exit(climate.explain(e))


if __name__ == "__main__":
    main()
