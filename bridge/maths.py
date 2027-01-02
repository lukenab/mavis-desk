"""Tính toán chính xác, thay cho Haiku tính nhẩm.

understand("15 phần trăm của 2 triệu 350 nghìn") -> "15/100*2350000"; câu còn chữ lạ thì None, để Haiku
viết ra phép tính (CALC ...). Biểu thức chỉ đi qua cây cú pháp, không bao giờ eval."""
import ast
import math
import re
import unicodedata
from decimal import Decimal
from fractions import Fraction

MAX_BITS = 4000  # chặn 9**9**9
SCALES = dict(ty=10**9, trieu=10**6, nghin=1000, ngan=1000, billion=10**9, million=10**6, thousand=1000)
FILLER = set("""mavis hey oi a ah nhe nha di tinh cho toi tui minh giup ho voi xem hay la bang may bao nhieu duoc ket qua thi sao roi tiep them
what s is how much many calculate compute work out the result equals equal to please and then can you tell me""".split())
CUE = r"\b(bang|tinh|may|bao nhieu|what|whats|how much|calculate|compute|equals?)\b"
ENGLISH = r"\b(what|whats|how|times|multiplied|divided|plus|minus|percent|of|root|squared|calculate|compute|the|is)\b"
WORDS = ((r"can bac (hai|2)( cua)?|(the )?square root( of)?", " sqrt "), (r"binh phuong|squared", " **2 "), (r"lap phuong|cubed", " **3 "),
         (r"mu|to the power( of)?", " ** "), (r"nhan( voi)?|times|multiplied by|[x×]", " * "), (r"chia( cho)?|divided by|÷|:", " / "),
         (r"cong( voi| them)?|plus", " + "), (r"tru( di)?|minus|−|–", " - "))


class CannotSolve(ValueError):
    pass


def plain(text):
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return "".join(c for c in text if not unicodedata.combining(c))


def vietnamese(heard):
    return plain(heard) != heard.lower() or not re.search(ENGLISH, plain(heard))


def number(text, vi):
    """"2.350.000", "2,350,000", "3,5", "3.5" -> chữ số kiểu Python. Một dấu rồi đúng 3 số: hàng nghìn, trừ 0.125 và 3.125 tiếng Anh."""
    if re.fullmatch(r"[1-9]\d{0,2}([.,])\d{3}(\1\d{3})*", text) and (vi or "," in text or text.count(".") > 1):
        return re.sub("[.,]", "", text)
    return text.replace(",", ".") if re.fullmatch(r"\d+([.,]\d+)?", text) else None


def understand(heard, last=None):
    """Biểu thức nếu cả câu chỉ là một phép tính, không thì None. last: kết quả vừa rồi, cho câu nối như "chia cho 3"."""
    vi, q = vietnamese(heard), re.sub("['’]", " ", plain(heard)).strip().rstrip("?!.")
    cue = re.search(CUE, q)
    if not cue and re.search(r"\d\s*[-/:–]\s*\d", q):  # ngày, giờ, tỉ số
        return None
    q = re.sub(r"(\d)\s*(%|phan tram|percent)\s*(cua|of)\b", r"\1 PCT ", q)
    if re.search(r"%|phan tram|percent", q):  # "100 cộng 10 phần trăm": để Haiku hiểu ý
        return None
    for pattern, sign in WORDS:
        q = re.sub(rf"(?<![a-z])({pattern})(?![a-z])", sign, q)
    out, scaled, before = [], False, ""
    for t in re.findall(r"\d[\d.,]*\d|\d|PCT|\*\*|[-+*/()=]|[a-z']+|\S", q):
        kind = "n"
        if n := number(t, vi) if t[0].isdigit() else None:
            if before == "n" or before == "scale" and not scaled:
                return None
            if before == "scale":
                out[-1] += "+" + n
            else:
                out.append(n)
        elif t in SCALES:
            if before != "n":
                return None
            out[-1] += f"*{SCALES[t]}"
            kind, scaled = "scale", True
        elif t == "PCT":
            out += ["/100", "*"]
            kind = "op"
        elif t in ("**", "*", "/", "+", "-", "(", ")", "sqrt"):
            out.append(t)
            kind = "op"
        elif t in FILLER or t in ("=", "'", ","):
            continue
        else:
            return None
        before = kind
    # số lẻ sau "triệu" mà không có đơn vị ("2 triệu 350") thì không đoán
    if any(re.search(r"\*10+\+[\d.]+$", t) for t in out):
        return None
    out = [str(float(solve(t)) if solve(t).denominator > 1 else solve(t)) if "*1" in t else t for t in out]
    if out and out[0] in ("*", "/", "+", "-", "**") and last is not None:
        out.insert(0, f"({last})")
    text = re.sub(r"sqrt(\([^()]*\)|[\d.]+)", lambda m: f"sqrt({m[1].strip('()')})", "".join(out))
    if not re.search(r"\d\)*(\*\*|[-+*/])|sqrt", text):
        return None
    try:
        solve(text)
    except ZeroDivisionError:
        pass
    except ValueError:
        return None
    return text


def order(text):
    """"CALC 50000000*1.06**5" của Haiku -> biểu thức, không phải lệnh tính thì None."""
    m = re.match(r"\s*CALC\b[:\s]*(.+)", text, re.S)
    return m and m[1].strip().rstrip(".=").replace("×", "*").replace("÷", "/").replace("^", "**").replace("−", "-").strip()


def solve(text):
    """Fraction nếu đúng tuyệt đối, float nếu có căn hay mũ lẻ. Lỗi: ZeroDivisionError, CannotSolve."""
    def go(n):
        if isinstance(n, ast.Constant) and re.fullmatch(r"\d{1,30}(\.\d{1,30})?", ast.get_source_segment(text, n)):  # không nhận 1e999999
            return Fraction(ast.get_source_segment(text, n))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            return -go(n.operand) if isinstance(n.op, ast.USub) else go(n.operand)
        if isinstance(n, ast.Name) and n.id == "pi":
            return math.pi
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == "sqrt" and len(n.args) == 1 and not n.keywords:
            x = go(n.args[0])
            if x < 0:
                raise CannotSolve("căn số âm")
            if isinstance(x, Fraction):
                a, b = math.isqrt(x.numerator), math.isqrt(x.denominator)
                if a * a == x.numerator and b * b == x.denominator:
                    return Fraction(a, b)
            return math.sqrt(x)
        if isinstance(n, ast.BinOp):
            a, b = go(n.left), go(n.right)
            if isinstance(n.op, ast.Add):
                return a + b
            if isinstance(n.op, ast.Sub):
                return a - b
            if isinstance(n.op, ast.Mult):
                return a * b
            if isinstance(n.op, ast.Div):
                return a / b
            if isinstance(n.op, ast.Pow):
                if isinstance(a, Fraction) and isinstance(b, Fraction) and b.denominator == 1:
                    if abs(b) * max(a.numerator.bit_length(), a.denominator.bit_length()) > MAX_BITS:
                        raise CannotSolve("số quá lớn")
                    return a ** int(b)
                r = float(a) ** float(b)
                if isinstance(r, complex):
                    raise CannotSolve("kết quả không phải số thực")
                return r
        raise CannotSolve("không phải phép tính")
    try:
        r = go(ast.parse(text, mode="eval").body)
    except ZeroDivisionError:
        raise
    except (SyntaxError, OverflowError, RecursionError, ValueError, TypeError) as e:
        raise CannotSolve(str(e)) from None
    if isinstance(r, float) and not math.isfinite(r):
        raise CannotSolve("số quá lớn")
    return r


def write(x, vi):
    """(số viết kiểu Việt hoặc Anh, có phải làm tròn không)"""
    swap = str.maketrans(",.", ".,") if vi else {}
    if abs(x) >= 10**15:
        digits, power = f"{Decimal(int(x)):.2e}".split("e")
        return f"{float(digits):g}".translate(swap) + (f" nhân 10 mũ {int(power)}" if vi else f" times 10 to the {int(power)}"), True
    places = 0 if abs(x) >= 10**5 else 2 if abs(x) >= 1 else min(12, 3 - math.floor(math.log10(abs(x)))) if x else 0
    exact = Fraction(x)
    if isinstance(x, Fraction) and round(x, 4) == x:  # 5,125 thì đọc đủ
        places = 4
    r = round(exact, places)
    s = f"{abs(r.numerator * 10**places // r.denominator):0{places + 1}d}"
    whole, rest = (s[:-places], s[-places:].rstrip("0")) if places else (s, "")
    return (("-" if r < 0 else "") + f"{int(whole):,}" + ("." + rest if rest else "")).translate(swap), r != exact


def pretty(text, vi):
    """Phép tính để hiện lên màn hình, cho cậu thấy Mavis nghe đúng số chưa."""
    text = re.sub(r"\d+(\.\d+)?", lambda m: f"{int(m[0].split('.')[0]):,}{m[1] or ''}".translate(str.maketrans(",.", ".,") if vi else {}), text)
    text = text.replace("sqrt", "căn" if vi else "sqrt").replace("**", "^").replace("*", "×")
    return re.sub(r"\s*([-+×/])\s*", r" \1 ", text).replace("( - ", "(-").strip().removeprefix("- ").join(("-" if text.startswith("-") else "", ""))


def reply(text, heard):
    """(tính được không, chữ hiện, chữ đọc, kết quả để tính tiếp)"""
    vi = vietnamese(heard)
    try:
        r = solve(text)
    except ZeroDivisionError:
        said = "Không chia cho 0 được, cậu ạ." if vi else "One cannot divide by zero, sir."
        return True, said, said, None
    except CannotSolve:
        said = "Tôi chưa tính được phép này, cậu ạ." if vi else "I cannot work that one out, sir."
        return False, said, said, None
    n, rounded = write(r, vi)
    about = ("khoảng " if vi else "roughly ") if rounded else ""
    shown = f"{pretty(text, vi)} = {about}{n}"
    said = f"{'Bằng ' if vi else 'That is '}{about}{n}{', cậu ạ.' if vi else ', sir.'}"
    return True, shown if len(shown) <= 100 else said, said, str(r) if isinstance(r, Fraction) else repr(r)
