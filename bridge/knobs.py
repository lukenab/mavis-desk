"""Lệnh chỉnh âm lượng và độ sáng bằng giọng nói. Hiểu ngay trên máy, 0 token."""
import re
import unicodedata

VOLUME, SCREEN = "volume", "brightness"
FLOOR = {VOLUME: 10, SCREEN: 5}  # nói "nhỏ lại" thì không xuống dưới mức này; muốn im hẳn thì nói "tắt tiếng"
STEP, BIT = 20, 10

# Lệnh chỉ gồm các chữ này (đã bỏ dấu) và số. Có chữ lạ thì là chuyện khác, không đoán bừa.
WORDS = set("""hey hi ok okay mavis marvis please can could would you re i m me my the a an it is s to at by of and now so very too much
make set turn put change adjust raise increase reduce lower decrease bring up down back off on all way bit little lot more less
volume sound voice speaker loud louder quiet quieter soft softer speak mute unmute muted un level percent
brightness bright brighter dim dimmer dark darker screen display light lighter high higher highest low lowest
maximum max minimum min full half what how current currently tell again sir want your
tang giam bot them am luong thanh do sang toi man hinh to lon nho be cao thap tieng loa noi lai len xuong hon chut xiu ti ty mot it
di nhe nha a oi nao da thieu nhat muc phan tram tat bat mo cho dat chinh de o con la bao nhieu may hien dang giup tui minh voi qua
cau hay nua gium vay cua""".split())
TENS = {w: str(n * 10) for n, w in enumerate("zero ten twenty thirty forty fifty sixty seventy eighty ninety hundred".split())}
LIKE_VOLUME = (r"\b(volume|sound|voice|speaker|loud\w*|quiet\w*|soft\w*|speak (up|louder)|un ?mute|muted?|am luong|am thanh|tieng|loa"
               r"|noi (to|nho|lon|be)|(to|nho|lon) (hon|len|lai|xuong|qua|nhat))\b|\bturn (it )?(up|down|back up|back down)\b")
LIKE_SCREEN = (r"\b(bright\w*|dim\w*|dark\w*|lighter|screen|display|do sang|man hinh|sang (hon|len|qua|nhat|lai)"
               r"|toi (hon|bot|nhat))\b")  # "toi di", "toi qua" có thể là "tôi đi", "tối qua"
UP = r"\b(up|raise|increase|louder|brighter|lighter|higher|more|tang|them|len|(to|lon|sang) (hon|len|lai))\b"
DOWN = (r"\b(down|lower|reduce|decrease|quieter|softer|dim|dimmer|darker|less|giam|bot|xuong|(nho|be)( tieng| hon| lai| di| xuong| bot)*"
        r"|toi (hon|bot|lai|di))\b")


def understand(heard, fold):
    return None if "nhớ" in unicodedata.normalize("NFC", heard.lower()) else parse(fold(heard))  # bỏ dấu thì "nhớ" thành "nhỏ"


def parse(q):
    """q đã bỏ dấu, chữ thường. (cái cần chỉnh, việc, số) hoặc None.
    Việc: mute, unmute, ask, set, up, down; aim là "tăng/giảm ... 50" không rõ tới 50 hay thêm 50."""
    q = " ".join(TENS.get(w, w) for w in q.split())
    words = q.split()
    if not words or not all(w in WORDS or w.isdigit() for w in words):
        return None
    volume, screen = re.search(LIKE_VOLUME, q), re.search(LIKE_SCREEN, q)
    if screen and volume and re.fullmatch(r"turn (it )?(up|down|back up|back down)", volume[0]):
        volume = None
    if bool(volume) == bool(screen):
        return None
    what = VOLUME if volume else SCREEN
    numbers = [int(w) for w in words if w.isdigit()]
    if len(numbers) > 1:
        return None
    if what == VOLUME and not numbers:
        if re.search(r"\bun ?mute\b|\b(bat|mo)( lai)? (tieng|loa|am thanh|am luong)\b|\b(sound|volume|voice|speaker)( back)? on\b"
                     r"|\bturn( back)? on\b", q):
            return what, "unmute", None
        if re.search(r"\bmuted?\b|\btat( het)? (tieng|loa|am thanh|am luong)\b|\b(sound|volume|voice|speaker) off\b|\bturn off\b", q):
            return what, "mute", None
    if re.search(r"\b(off|on|tat|bat|mo)\b", q):  # tắt hẳn màn hình thì chưa có
        return None
    up, down = bool(re.search(UP, q)), bool(re.search(DOWN, q))
    if m := re.search(r"\btoo (loud|bright|high|quiet|soft|dark|dim|low)\b|\b(to|lon|sang|cao|nho|be|toi|thap) qua\b", q):
        up = (m[1] or m[2]) in ("quiet", "soft", "dark", "dim", "low", "nho", "be", "toi", "thap")
        down = not up
    if re.search(r"\bhalf\b", q) and not numbers:
        numbers = [50]
    if numbers:
        n = min(numbers[0], 100)
        if re.search(r"\b(by|them|bot) \d", q) and up != down:
            return what, "up" if up else "down", n
        if up == down or re.search(r"\b(to|at|len|xuong|con|muc|o|la|thanh) \d", q):
            return what, "set", n
        return what, "aim up" if up else "aim down", n
    if re.search(r"\b(max|maximum|highest|full|toi da|(to|lon|cao|sang) nhat|all the way up)\b", q):
        return what, "set", 100
    if re.search(r"\b(min|minimum|lowest|toi thieu|(nho|be|thap|toi) nhat|all the way down)\b", q):
        return what, "set", FLOOR[what]
    if re.search(r"\b(what|how|bao nhieu|may)\b", q):
        return what, "ask", None
    if up == down:
        return None
    small = re.search(r"\b(bit|little|chut|xiu|ti|ty)\b", q)
    return what, "up" if up else "down", BIT if small else STEP


def target(what, op, n, now):
    """Mức mới, tính từ mức hiện tại."""
    if op.startswith("aim"):  # "tăng âm lượng 50": đang 30 thì tới 50, đang 60 thì thêm 50
        up = op.endswith("up")
        op = "set" if (n > now if up else n < now) else op[4:]
    if op == "set":
        return n
    if op == "up":
        return min(100, round((now + n) / 10) * 10)
    return min(now, max(FLOOR[what], round((now - n) / 10) * 10))  # đang tắt tiếng mà nói "nhỏ lại" thì vẫn tắt


def said(what, before, after):
    """(chữ hiện, chữ đọc)"""
    if what == VOLUME and not after:
        return ("Muted, sir.",) * 2 if before else ("Already muted, sir.",) * 2
    word = "already at" if before == after else "at"
    line = f"{what.capitalize()} {word} {after}{{}}, sir."
    return line.format("%"), line.format(" percent")
