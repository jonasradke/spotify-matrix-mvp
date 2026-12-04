"""Build matrixd/fontdata/<family>.json, the pixel fonts the panel can use.

    python tools/make_fontdata.py <spleen folder> <terminus folder> <old fonts.py>

- modern:   Spleen 5x8 ... 32x64 (BSD-2, https://github.com/fcambus/spleen)
- terminal / terminal_bold: Terminus 12 ... 32, normal and bold (SIL OFL 1.1,
  https://terminus-font.sourceforge.net), plus 2x digits for big clocks. Its smallest
  size is 6x12, so text is a little larger than with the others.
- classic:  the original hand-drawn 5x7 font of this project, in whole-number sizes.

Only the characters the Matrix can show are kept (Latin-1 and a few typographic signs),
each glyph as one integer per row (bit 0 = rightmost column)."""

import json
import sys
from pathlib import Path

TEXT = set(range(32, 127)) | set(range(160, 256)) | {ord(c) for c in "–—‘’‚“”„…•€·"}
CLOCK = {ord(c) for c in "0123456789: .-"}
DEST = Path(__file__).resolve().parent.parent / "matrixd" / "fontdata"


def parse_bdf(path: Path, keep: set[int]) -> dict:
    font, cp, rows, in_bitmap = {"glyphs": {}}, None, [], False
    for line in path.read_text(encoding="latin-1").splitlines():
        key, _, rest = line.partition(" ")
        if key == "FONTBOUNDINGBOX":
            w, h, _x, y = map(int, rest.split())
            font.update(w=w, h=h, ascent=h + y)
        elif key == "ENCODING":
            cp = int(rest)
        elif key == "BBX":
            assert list(map(int, rest.split()))[:2] == [font["w"], font["h"]], f"{path}: not a fixed cell"
        elif key == "BITMAP":
            in_bitmap, rows = True, []
        elif key == "ENDCHAR":
            in_bitmap = False
            if cp in keep:
                nbits = len(rows[0]) * 4
                font["glyphs"][chr(cp)] = [int(r, 16) >> (nbits - font["w"]) for r in rows]
        elif in_bitmap:
            rows.append(line.strip())
    return font


def scaled(font: dict, k: int, keep: set[int] | None = None) -> dict:
    def row(r: int) -> int:
        out = 0
        for c in range(font["w"]):
            bit = r >> (font["w"] - 1 - c) & 1
            out = out << k | ((1 << k) - 1 if bit else 0)
        return out
    glyphs = {ch: [row(r) for r in rows for _ in range(k)] for ch, rows in font["glyphs"].items()
              if keep is None or ord(ch) in keep}
    return {"w": font["w"] * k, "h": font["h"] * k, "ascent": font["ascent"] * k, "glyphs": glyphs}


def classic(old_fonts_py: Path) -> dict:
    ns: dict = {}
    src = old_fonts_py.read_text(encoding="utf-8")
    exec(src[src.index("_G = {"):src.index("_FALLBACK")], ns)  # the glyph table only
    base_glyphs = {}
    for ch, rows in ns["_G"].items():
        w = len(rows[0])
        base_glyphs[ch] = (w, [int(r.replace("#", "1").replace(".", "0"), 2) << (5 - w) for r in rows])
    base = {"w": 5, "h": 8, "ascent": 7,  # one empty row below as the descent
            "glyphs": {ch: rows + [0] for ch, (w, rows) in base_glyphs.items()}}
    # narrow glyphs (I, :, ., !) were proportional: keep their columns at the left, ink is trimmed at load
    return {f"5x7@{k}": scaled(base, k) for k in range(1, 9)}


def main(spleen: str, terminus: str, old_fonts_py: str) -> None:
    sp, te = Path(spleen), Path(terminus)
    families = {
        "modern": {s: parse_bdf(sp / f"spleen-{s}.bdf", CLOCK if s == "32x64" else TEXT)
                   for s in ("5x8", "6x12", "8x16", "12x24", "16x32", "32x64")},
        "classic": classic(Path(old_fonts_py)),
    }
    for fam, weight in (("terminal", "n"), ("terminal_bold", "b")):
        sizes = {}
        for px in (12, 16, 20, 24, 32):
            sizes[f"t{px}"] = parse_bdf(te / f"ter-u{px}{weight}.bdf", TEXT)
        sizes["t32@2"] = scaled(sizes["t32"], 2, CLOCK)
        families[fam] = sizes
    DEST.mkdir(exist_ok=True)
    for old in DEST.glob("*.json"):
        old.unlink()
    for fam, sizes in families.items():
        dest = DEST / f"{fam}.json"
        dest.write_text(json.dumps(sizes, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        print(fam, dest.stat().st_size, "bytes", {k: (v["w"], v["h"], len(v["glyphs"])) for k, v in sizes.items()})


if __name__ == "__main__":
    main(*sys.argv[1:4])
