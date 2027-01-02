"""Chế độ hồ cá trên màn hình của Mavis bằng giọng nói. Hiểu ngay trên máy, 0 token."""
import re

TANK = r"(ho|be|man hinh ho) (ca|kieng)( canh)?"
FISH = r"(the |my |an )?(aquarium|aquariums|fish ?tank|fish)"
GO = r"(chuyen|doi|qua|sang|vao|mo|bat|hien|xem|ve|cho (tui|toi|minh) xem)"
IN = (rf"({GO} )*(man hinh )?(che do |mode )?{TANK}( mode)?( len)?"
      r"|(chuyen|truyen)( sang| qua| vao| ve)?( che do)? (ho|hop|hoi|hot|o|bo|hu) (ca|cat|cac|cao|kha|ga)"  # Whisper hay viết lệch câu ngắn
      rf"|((switch|change|go|turn|move)( it)?( over)?( back)?( to| into| on)? |(open|show|start|enter|display)( me| up)? |put on )?{FISH}( mode| screen| view)?( on)?")
OUT = (rf"(thoat|tat|dong|roi|ra|het)( khoi)?( che do| man hinh)? ({TANK}|ca)|({GO} )*(man hinh|trang|che do) (chinh|binh thuong|mavis)|ve trang chu"
       r"|((quay|tro|di|chuyen|ra|cho|lai) )*(ve|vi|be|de|lai|toi|den|ra|voi|why|way) (cai )?(man|mang|mat|manh) (hinh|hin) (chinh|chin|chih|trinh|chien)"
       rf"|(exit|close|leave|quit|stop|hide|end|turn off|switch off)( from)? {FISH}( mode| screen| view)?|turn {FISH}( mode)? off"
       r"|((go|switch|change|take me)( back)?( to)? |back to )(the )?(home|main|normal)( screen| page| mode)?|home screen")
FEED = rf"cho (dan |may con )?ca an( com| moi)?|feed( the| my)? fish(es)?|(tha|rai) (thuc an|moi)( cho ca)?"
NOT = r"\b(dung|khong|don t|do not|never)\b"
EDGE = r"(hey|hi|ok|okay|mavis|marvis|oi|please|can you|could you|hay|giup (tui|toi|minh)|di|nhe|nha|a|voi|giup|sir|now|ngay)"


def understand(heard, fold):
    """"in" mở hồ cá, "out" thoát, "feed" cho ăn, hoặc None."""
    q = re.sub(rf"( {EDGE})+$", "", re.sub(rf"^({EDGE} )+", "", fold(heard)))
    if re.search(NOT, q) or q == "fish":
        return None
    return next((op for op, pattern in (("out", OUT), ("feed", FEED), ("in", IN)) if re.fullmatch(pattern, q)), None)


def order(text):
    """Haiku hiểu ra câu nghe sai là lệnh hồ cá: "TANK in"."""
    m = re.fullmatch(r"TANK (in|out|feed)\.?", text.strip())
    return m and m[1]
