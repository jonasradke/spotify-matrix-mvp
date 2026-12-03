"""Album art: download, scale to panel size, pick an accent colour. LRU-cached."""

from __future__ import annotations

import asyncio
import colorsys
import logging
from collections import OrderedDict
from io import BytesIO

import httpx
from PIL import Image

log = logging.getLogger(__name__)

RGB = tuple[int, int, int]


def accent_color(img: Image.Image) -> RGB:
    """A vivid, reasonably common colour from the image (for progress bar / LEDs)."""
    small = img.convert("RGB").resize((32, 32))
    pal = small.quantize(colors=8, method=Image.Quantize.MEDIANCUT)
    palette = pal.getpalette() or []
    best, best_score = (255, 255, 255), -1.0
    total = 32 * 32
    for count, idx in pal.getcolors() or []:
        r, g, b = palette[idx * 3: idx * 3 + 3]
        _, light, sat = colorsys.rgb_to_hls(r / 255, g / 255, b / 255)
        if light < 0.12 or light > 0.92:  # near black / white
            continue
        score = (count / total) ** 0.5 * (0.25 + sat) * (1 - abs(light - 0.55))
        if score > best_score:
            best, best_score = (r, g, b), score
    if best_score < 0:
        return (255, 255, 255)
    # Make sure it is bright enough to read on the LEDs.
    h, light, sat = colorsys.rgb_to_hls(*(c / 255 for c in best))
    r, g, b = colorsys.hls_to_rgb(h, max(light, 0.5), sat)
    return int(r * 255), int(g * 255), int(b * 255)


def process(data: bytes, size: tuple[int, int]) -> tuple[Image.Image, RGB]:
    img = Image.open(BytesIO(data)).convert("RGB")
    if img.size != size:
        img = img.resize(size, Image.Resampling.LANCZOS)
    return img, accent_color(img)


class ArtCache:
    def __init__(self, http: httpx.AsyncClient, size: tuple[int, int] = (64, 64), capacity: int = 64):
        self.http = http
        self.size = size
        self.capacity = capacity
        self._cache: OrderedDict[str, tuple[Image.Image, RGB]] = OrderedDict()

    def get_cached(self, url: str) -> tuple[Image.Image | None, RGB | None]:
        hit = self._cache.get(url)
        if hit is None:
            return None, None
        self._cache.move_to_end(url)
        return hit

    async def fetch(self, url: str) -> tuple[Image.Image | None, RGB | None]:
        cached = self.get_cached(url)
        if cached[0] is not None:
            return cached
        try:
            r = await self.http.get(url, timeout=10)
            r.raise_for_status()
            result = await asyncio.to_thread(process, r.content, self.size)
        except Exception as e:  # network or broken image: show text fallback instead
            log.info("album art failed (%s): %s", url, e)
            return None, None
        self._cache[url] = result
        while len(self._cache) > self.capacity:
            self._cache.popitem(last=False)
        return result
