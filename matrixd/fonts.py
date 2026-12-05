"""Pixel fonts for the LED panel, in families the user picks (settings.display.font):

  modern         Spleen (BSD-2, fontdata/LICENSE-spleen)
  terminal       Terminus (SIL OFL 1.1, fontdata/LICENSE-terminus)
  terminal_bold  Terminus bold
  classic        the original hand-drawn 5x7 font, in whole-number sizes

Every size is a real bitmap font, drawn pixel-exact: no scaling up,
no anti-aliasing blur on the LEDs, the same on the Pi and in the emulator. Glyphs are
trimmed to their ink so text is spaced proportionally; digits share one width so a
clock does not jitter. ``y`` always means the top of the capital letters.

``scale`` picks a size by capital height (1 on a 64 px panel, 2 on 128 px). ``fit()``
picks the largest font that fits a box. The compositor calls ``use()`` with the chosen
family before every frame; rendering happens on one thread.
"""

from __future__ import annotations

import json
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

_DATA = Path(__file__).with_name("fontdata")
DIGITS = "0123456789"
FAMILIES = {"modern": "Modern", "terminal": "Terminal", "terminal_bold": "Terminal fett", "classic": "Klassisch"}
DEFAULT = "modern"
_CAP_FOR_SCALE = {1: 6, 2: 11, 3: 15, 4: 20}
_active = DEFAULT


def use(family: str) -> None:
    global _active
    _active = family if family in FAMILIES else DEFAULT


def active() -> str:
    return _active


@dataclass
class Font:
    name: str
    w: int
    h: int
    ascent: int  # rows above the baseline
    glyphs: dict[str, list[int]]
    cap_top: int = 0  # first row with ink in "H"
    _cols: dict[str, tuple[int, int]] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        self.cap_top = self._ink_rows("H" if "H" in self.glyphs else "0")[0]
        for ch, rows in self.glyphs.items():
            self._cols[ch] = self._ink_cols(rows)
        digits = [self._cols[d] for d in DIGITS if d in self._cols]
        if digits:  # tabular digits: one shared width
            span = (min(l for l, _ in digits), max(r for _, r in digits))
            for d in DIGITS:
                if d in self._cols:
                    self._cols[d] = span

    def _ink_rows(self, ch: str) -> tuple[int, int]:
        rows = [i for i, r in enumerate(self.glyphs[ch]) if r]
        return rows[0], rows[-1]

    def _ink_cols(self, rows: list[int]) -> tuple[int, int]:
        bits = 0
        for r in rows:
            bits |= r
        if not bits:  # space and other blanks
            return 0, max(1, self.w // 2) - 1
        cols = [c for c in range(self.w) if bits >> (self.w - 1 - c) & 1]
        return cols[0], cols[-1]

    @property
    def cap(self) -> int:
        """Height of a capital letter or digit."""
        return self.ascent - self.cap_top

    @property
    def descent(self) -> int:
        return self.h - self.ascent

    @property
    def spacing(self) -> int:
        return max(1, self.w // 6)

    @property
    def line_height(self) -> int:
        """Baseline to baseline for wrapped text (room for descenders)."""
        return self.cap + self.descent + max(1, self.cap // 4)

    def resolve(self, ch: str) -> str:
        if ch in self.glyphs:
            return ch
        for alt in (ch.upper(), unicodedata.normalize("NFKD", ch)[:1], unicodedata.normalize("NFKD", ch)[:1].upper()):
            if alt in self.glyphs:  # classic has capitals only; ő -> o
                return alt
        return "?" if "?" in self.glyphs else " "

    def advance(self, ch: str) -> int:
        l, r = self._cols[self.resolve(ch)]
        return r - l + 1

    def mask(self, ch: str) -> Image.Image:
        return _mask(self.name, self.resolve(ch))


@lru_cache(maxsize=None)
def family(name: str) -> dict[str, Font]:
    """All sizes of a family, smallest capitals first."""
    raw = json.loads((_DATA / f"{name}.json").read_text(encoding="utf-8"))
    fonts = [Font(f"{name}/{size}", f["w"], f["h"], f["ascent"], _fill_umlauts(f["glyphs"], f["w"]))
             for size, f in raw.items()]
    return {f.name.split("/", 1)[1]: f for f in sorted(fonts, key=lambda f: (f.cap, f.w))}


_UMLAUTS = {"ä": "a", "ö": "o", "ü": "u", "Ä": "A", "Ö": "O", "Ü": "U", "ß": "s"}


def _fill_umlauts(glyphs: dict, w: int) -> dict:
    """Some small sizes have blank umlauts and degree signs: build umlauts from the base letter
    plus two dots (lowercase, where there is room above), else use the plain letter."""
    glyphs = dict(glyphs)
    for ch, base in _UMLAUTS.items():
        rows = glyphs.get(ch)
        if rows is not None and any(rows) or base not in glyphs:
            continue
        new = list(glyphs[base])
        ink = [i for i, r in enumerate(new) if r]
        if ch.islower() and ch != "ß" and ink and ink[0] >= 2:
            cols = [x for x in range(w) if any(r >> (w - 1 - x) & 1 for r in new)]
            new[ink[0] - 2] |= (1 << (w - 1 - cols[0])) | (1 << (w - 1 - cols[-1]))
        glyphs[ch] = new
    if "°" in glyphs and not any(glyphs["°"]) and w >= 3:  # blank degree sign: a small ring at the top
        ring = [0b010, 0b101, 0b010]
        glyphs["°"] = [ring[i] << (w - 3) if i < 3 else 0 for i in range(len(glyphs["°"]))]
    return glyphs


def _all(fam: str | None) -> list[Font]:
    return list(family(fam or _active).values())


@lru_cache(maxsize=4096)
def _mask(name: str, ch: str) -> Image.Image:
    fam, size = name.split("/", 1)
    f = family(fam)[size]
    l, r = f._cols[ch]
    img = Image.new("1", (r - l + 1, f.h))
    px = img.load()
    for y, row in enumerate(f.glyphs[ch]):
        for x in range(l, r + 1):
            if row >> (f.w - 1 - x) & 1:
                px[x - l, y] = 1
    return img


def get(scale: int = 1, fam: str | None = None) -> Font:
    """The font whose capitals are closest to the size for ``scale`` (larger on a tie)."""
    want = _CAP_FOR_SCALE.get(scale, 5 * scale)
    return min(_all(fam), key=lambda f: (abs(f.cap - want), -f.cap))


def _font(scale: int, font: Font | None) -> Font:
    return font if font is not None else get(scale)


def text_width(text: str, scale: int = 1, spacing: int | None = None, font: Font | None = None) -> int:
    f = _font(scale, font)
    if not text:
        return 0
    gap = f.spacing if spacing is None else spacing
    return sum(f.advance(c) for c in text) + gap * (len(text) - 1)


def fit(text: str, max_w: int, max_h: int, spacing: int | None = None, min_h: int = 0,
        fam: str | None = None) -> Font:
    """The largest font in which ``text`` fits ``max_w`` wide with capitals at most ``max_h`` high
    (fonts with capitals under ``min_h`` are skipped unless nothing else fits)."""
    fonts = _all(fam)
    best = fonts[0]
    for f in fonts:
        if min_h <= f.cap <= max_h and text_width(text, spacing=spacing, font=f) <= max_w:
            best = f
    return best


def draw_text(draw: ImageDraw.ImageDraw, xy: tuple[int, int], text: str, fill, scale: int = 1,
              spacing: int | None = None, font: Font | None = None) -> int:
    """Draw with the top of the capitals at ``xy``. Returns the x after the last glyph."""
    f = _font(scale, font)
    gap = f.spacing if spacing is None else spacing
    x, y = xy
    for i, ch in enumerate(text):
        draw.bitmap((x, y - f.cap_top), f.mask(ch), fill=fill)
        x += f.advance(ch) + (gap if i < len(text) - 1 else 0)
    return x


def draw_centered(draw: ImageDraw.ImageDraw, width: int, y: int, text: str, fill, scale: int = 1,
                  spacing: int | None = None, font: Font | None = None) -> None:
    x = (width - text_width(text, scale, spacing, font)) // 2
    draw_text(draw, (x, y), text, fill, scale, spacing, font)
