"""Tạo src/fonts.h (định dạng VLW của LovyanGFX) từ Cascadia Mono có sẵn trong Windows.
Cascadia Mono: (c) Microsoft, giấy phép SIL Open Font License 1.1."""
import struct, sys, unicodedata
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

SRC = sys.argv[1] if len(sys.argv) > 1 else r"C:\Windows\Fonts\CascadiaMono.ttf"
VI = "ăâđêôơưĂÂĐÊÔƠƯ"
TONES = ["\u0300", "\u0301", "\u0309", "\u0303", "\u0323"]
chars = {chr(c) for c in range(0x21, 0x7F)} | set(VI) | set("·…–—“”‘’→×°")
for v in "aăâeêioôơuưyAĂÂEÊIOÔƠUƯY":
    chars |= {unicodedata.normalize("NFC", v + t) for t in TONES}
FULL = "".join(sorted(chars))
SIZES = [("F12", 12, 400, FULL), ("F15", 15, 600, FULL), ("F26", 26, 700, "%-0123456789<")]

def build(size, weight, text):
    f = ImageFont.truetype(SRC, size)
    f.set_variation_by_axes([weight])
    asc, desc = f.getmetrics()
    adv = round(f.getlength("0"))
    heads, bitmaps = [], []
    for ch in sorted(text):
        im = Image.new("L", (size * 3, size * 3), 0)
        ImageDraw.Draw(im).text((size, size * 2), ch, font=f, fill=255, anchor="ls")
        box = im.getbbox()
        assert box, repr(ch)
        g = im.crop(box)
        heads.append(struct.pack(">IIIIiiI", ord(ch), g.height, g.width, adv,
                                 size * 2 - box[1], box[0] - size, 0))
        bitmaps.append(g.tobytes())
    data = struct.pack(">IIIIii", len(heads), 11, size, 0, asc, desc) + b"".join(heads) + b"".join(bitmaps)
    return data, adv, asc + desc

out = ["// File tự sinh bởi tools/make_fonts.py, đừng sửa tay.",
       "// Cascadia Mono (c) Microsoft, SIL Open Font License 1.1", "#pragma once", "#include <Arduino.h>"]
for name, size, weight, text in SIZES:
    data, adv, h = build(size, weight, text)
    out.append(f"constexpr int {name}_ADV = {adv};")
    out.append(f"const uint8_t {name}_VLW[] PROGMEM = {{")
    out += [",".join(map(str, data[i:i + 32])) + "," for i in range(0, len(data), 32)]
    out.append("};")
    print(name, "glyphs", len(text), "adv", adv, "height", h, "bytes", len(data))
Path(__file__).resolve().parent.parent.joinpath("src/fonts.h").write_text("\n".join(out) + "\n", encoding="utf-8")
