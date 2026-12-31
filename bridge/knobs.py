"""Lệnh chỉnh âm lượng và độ sáng bằng giọng nói. Hiểu ngay trên máy, 0 token.
Mặc định là của máy tính; nói "your volume", "nói nhỏ lại" thì chỉnh loa và màn hình của chính Mavis."""
import re
import unicodedata
from difflib import get_close_matches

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
cau hay nua gium vay cua computer pc laptop windows system monitor monitors screens both yours yourself board are tinh ban""".split())
TENS = {w: str(n * 10) for n, w in enumerate("zero ten twenty thirty forty fifty sixty seventy eighty ninety hundred".split())}
KEYS = "volume brightness brighter louder quieter unmute".split()  # nghe lệch vài chữ cái thì vẫn nhận ra
SLIPS = dict.fromkeys(("ap", "app", "op", "ups"), "up") | dict.fromkeys(("dao", "dow", "dawn", "done", "town"), "down")
LIKE_VOLUME = (r"\b(volume|sound|voice|speaker|loud\w*|quiet\w*|soft\w*|speak (up|louder)|un ?mute|muted?|am luong|am thanh|tieng|loa"
               r"|noi (to|nho|lon|be)|(to|nho|lon) (hon|len|lai|xuong|qua|nhat))\b|\bturn (it )?(up|down|back up|back down)\b")
LIKE_SCREEN = (r"\b(bright\w*|dim\w*|dark\w*|lighter|screens?|display|monitors?|do sang|man hinh|sang (hon|len|qua|nhat|lai)"
               r"|toi (hon|bot|nhat))\b")  # "toi di", "toi qua" có thể là "tôi đi", "tối qua"
UP = r"\b(up|raise|increase|louder|brighter|lighter|higher|more|tang|them|len|(to|lon|sang) (hon|len|lai))\b"
DOWN = (r"\b(down|lower|reduce|decrease|quieter|softer|dim|dimmer|darker|less|giam|bot|xuong|(nho|be)( tieng| hon| lai| di| xuong| bot)*"
        r"|toi (hon|bot|lai|di))\b")


MINE = r"\b(your|yours|yourself|you (re|are)|speak|mavis|marvis|board|noi (to|nho|lon|be|lai)|cua (cau|ban))\b"


def understand(heard, fold):
    """(của Mavis hay của máy tính, cái cần chỉnh, việc, số) hoặc None."""
    if "nhớ" in unicodedata.normalize("NFC", heard.lower()):  # bỏ dấu thì "nhớ" thành "nhỏ"
        return None
    q = re.sub(r"^((hey|hi|ok|okay) )?(mavis|marvis) ", "", fold(heard))
    found = parse(tidy(q))
    return found and (bool(re.search(MINE, q)), *found)


def tidy(q):
    """Sửa chữ Whisper nghe lệch: "volum" -> volume, "volume ap" -> volume up."""
    q = re.sub(r"^(tang|tan|tam) (am|ap|an|anh|ang|em|om)( \w+)?$", "tang am luong", q)  # "Tăng am dơm"
    q = re.sub(r"^(giam|giang|gian|dam|ram) (am|ap|an|anh|ang|em|om)( \w+)?$", "giam am luong", q)
    q = re.sub(r"\b(vol|vo (lum|lung|lom|lun))\b", "volume", re.sub(r"\b(ap|an|ang|anh) luong\b", "am luong", q))
    words = [w if w in WORDS or len(w) < 5 else (get_close_matches(w, KEYS, 1, 0.8) or [w])[0] for w in q.split()]
    if {"volume", "brightness"} & set(words):
        words = [SLIPS.get(w, w) for w in words]
    return " ".join(words)


def order(text):
    """Haiku hiểu ra câu nghe sai là một lệnh: "KNOB volume up" -> như understand()."""
    m = re.fullmatch(r"KNOB (volume|brightness) (up|down|mute|unmute|\d{1,3})%?\.?", text.strip())
    if not m or m[1] == SCREEN and "mute" in m[2]:
        return None
    if m[2].isdigit():
        return False, m[1], "set", min(int(m[2]), 100)
    return False, m[1], m[2], None if "mute" in m[2] else STEP


def unclear(heard, fold):
    """Câu rất ngắn có nhắc âm lượng hay độ sáng mà không rõ muốn gì: (của Mavis hay không, cái cần chỉnh) để hỏi lại."""
    q = re.sub(r"^((hey|hi|ok|okay) )?(mavis|marvis) ", "", tidy(fold(heard)))
    if len(q.split()) > 3 or not (m := re.search(r"\b(volume|am luong)\b|\b(brightness|do sang)\b", q)):
        return None
    return bool(re.search(MINE, q)), VOLUME if m[1] else SCREEN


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
    if up == down:
        return (what, "ask", None) if not up and re.search(r"\b(what|how|bao nhieu|la may)\b", q) else None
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


def said(mine, what, before, after):
    """(chữ hiện, chữ đọc). before, after: mức từng màn hình hoặc loa, trước và sau khi chỉnh."""
    if what == VOLUME and not after[0]:
        whose = "I am" if mine else "Your computer is"
        return (f"{whose} {'now' if before[0] else 'already'} muted, sir.",) * 2
    whose = ("My volume" if mine else "Computer volume") if what == VOLUME else "My screen" if mine else "Screen brightness"
    levels = " and ".join(f"{n}{{0}}" for n in (after if len(set(after)) > 1 else after[:1]))
    line = f"{whose} {'already at' if before == after else 'at'} {levels}, sir."
    return line.format("%"), line.format(" percent")
