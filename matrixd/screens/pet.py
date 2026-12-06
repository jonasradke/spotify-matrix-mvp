"""Idle mode "pet": a small creature in its room, living along with the day (see matrixd/pet.py)."""

from __future__ import annotations

import math
import random

from PIL import Image, ImageDraw

from .. import fonts
from ..scheduler import in_quiet_hours
from .base import RenderContext, Screen, dim, hex_rgb

FLOOR = 52  # the pet stands on this row (64 px canvas)
_HEART = [".x.x.", "xxxxx", "xxxxx", ".xxx.", "..x.."]
_NOTE = ["..xx", "..x.", "..x.", "xxx.", "xx.."]
_Z = ["xxx", "..x", ".x.", "x..", "xxx"]
_APPLE = ["..g..", ".rrr.", "rrrrr", "rrrrr", ".rrr."]


def _sprite(draw: ImageDraw.ImageDraw, x: int, y: int, rows: list[str], colors: dict) -> None:
    for j, line in enumerate(rows):
        for i, ch in enumerate(line):
            if ch != ".":
                draw.point((x + i, y + j), fill=colors.get(ch, colors.get("x")))


class PetScreen(Screen):
    def __init__(self, seed: int = 2) -> None:
        self.rnd = random.Random(seed)
        self.x = 34.0
        self.target = 34.0
        self.next_move = 0.0
        self.facing = 1
        self._last: float | None = None
        self.hop_at = -10.0

    def fps(self, ctx: RenderContext) -> float:
        return 15.0

    def mood(self, ctx: RenderContext) -> str:
        pet = ctx.state.pet
        if pet is None:
            return "happy"
        s = ctx.settings.idle
        asleep = (22.5, 7.0)
        if s.quiet_start != s.quiet_end:  # its bedtime is the panel's quiet time
            qs, qe = (int(v[:2]) + int(v[3:]) / 60 for v in (s.quiet_start, s.quiet_end))
            asleep = (qs, qe)
        pb = ctx.state.playback
        music_ago = None
        if pb is not None and pb.last_playing:
            music_ago = 0.0 if pb.is_playing else max(0.0, ctx.t - pb.last_playing)
        rain = ctx.state.rain
        raining = bool(rain is not None and ctx.t - rain.at < 1200 and
                       (rain.summary(ctx.now.astimezone()) or {}).get("now"))
        return pet.mood(mono=ctx.t, hour=ctx.now.hour + ctx.now.minute / 60, asleep_hours=asleep,
                        weather=ctx.state.info.fresh("weather", ctx.t), raining=raining, music_ago=music_ago)

    def render(self, ctx: RenderContext) -> Image.Image:
        dt = 0.0 if self._last is None or ctx.t - self._last > 1 else ctx.t - self._last
        self._last = ctx.t
        mood = self.mood(ctx)
        t = ctx.t
        night = ctx.now.hour >= 20 or ctx.now.hour < 7
        img = Image.new("RGB", (64, 64))
        draw = ImageDraw.Draw(img)
        lamp = 0.55 if mood == "sleep" else 1.0
        # the room: wall, window, floor, a plant
        for y in range(FLOOR + 1):
            draw.line((0, y, 64, y), fill=dim((34, 28, 46) if not night else (20, 18, 32), lamp * (0.8 + 0.2 * y / FLOOR)))
        sky = (8, 10, 30) if night else ((120, 135, 150) if mood == "rain" else (110, 170, 235))
        draw.rectangle((5, 8, 22, 22), fill=(70, 55, 40))
        draw.rectangle((6, 9, 21, 21), fill=sky)
        if night:
            draw.point((17, 12), fill=(220, 220, 255))
            draw.point((9, 16), fill=(160, 160, 200))
        elif mood == "rain":
            for i in range(6):
                rx = 6 + (i * 5 + int(t * 12)) % 16
                ry = 9 + (i * 7 + int(t * 30)) % 12
                draw.point((rx, ry), fill=(70, 120, 220))
        elif mood == "hot":
            draw.ellipse((14, 11, 19, 16), fill=(255, 220, 80))
        draw.line((13, 9, 13, 21), fill=(70, 55, 40))
        draw.line((6, 15, 21, 15), fill=(70, 55, 40))
        draw.rectangle((0, FLOOR + 1, 64, 64), fill=dim((90, 60, 40), lamp))
        for x in range(0, 64, 9):
            draw.line((x, FLOOR + 1, x, 64), fill=dim((75, 48, 32), lamp))
        draw.rectangle((54, FLOOR - 5, 59, FLOOR), fill=(150, 80, 50))  # plant pot
        for i, (dx, h) in enumerate(((0, 9), (2, 12), (4, 8))):
            sway = round(math.sin(t * 0.8 + i) * 0.6)
            draw.line((55 + dx, FLOOR - 5, 55 + dx + sway, FLOOR - 5 - h), fill=(50, 150, 70))

        # walking about when it is in the mood
        if mood in ("happy", "cold", "hot", "hungry"):
            if t >= self.next_move:
                self.target = self.rnd.uniform(12, 42)
                self.next_move = t + self.rnd.uniform(4, 9)
                if self.rnd.random() < 0.25 and mood == "happy":
                    self.hop_at = t
            speed = 6 if mood != "hungry" else 3
            if abs(self.target - self.x) > 0.5:
                step = min(abs(self.target - self.x), speed * dt)
                self.facing = 1 if self.target > self.x else -1
                self.x += step * self.facing
        walking = abs(self.target - self.x) > 0.5 and mood in ("happy", "cold", "hot", "hungry")
        self._draw_pet(draw, ctx, mood, walking)
        out = img.resize((ctx.width, ctx.height), Image.Resampling.NEAREST)
        # the time, small, top right; the name under it
        k = ctx.scale
        od = ImageDraw.Draw(out)
        f = fonts.get(k)
        text = ctx.now.strftime("%H:%M")
        x = ctx.width - fonts.text_width(text, font=f) - 3 * k
        fonts.draw_text(od, (x, 3 * k), text, dim((235, 235, 235), lamp), font=f)
        name = ctx.settings.idle.pet_name
        small = fonts.get(1)
        if fonts.text_width(name, font=small) <= ctx.width - 26 * k:
            nx = ctx.width - fonts.text_width(name, font=small) - 3 * k
            fonts.draw_text(od, (nx, 5 * k + f.cap), name, dim(hex_rgb(ctx.settings.idle.color), 0.6 * lamp, 30),
                            font=small)
        return out

    def _draw_pet(self, draw: ImageDraw.ImageDraw, ctx: RenderContext, mood: str, walking: bool) -> None:
        t = ctx.t
        color = hex_rgb(ctx.settings.idle.color)
        dark = dim(color, 0.55)
        x, y = int(round(self.x)), FLOOR
        w, h = 16, 13
        tilt = 0
        if mood == "sleep":
            h = 11 + round(math.sin(t * 1.2) * 0.6)  # slow breathing
            x = 32
            self.x = self.target = 32.0
        elif mood == "dance":
            beat = math.sin(t * math.pi * 2.0)
            h = 13 + round(beat * 2)
            w = 16 - round(beat)
            tilt = round(math.sin(t * math.pi) * 2)
            y -= max(0, round(math.sin(t * math.pi * 2.0) * 2))
        elif mood == "love":
            y -= round(abs(math.sin(t * 6)) * 3)
        elif walking:
            y -= round(abs(math.sin(t * 8)))
        if 0 <= t - self.hop_at < 0.5:
            y -= round(math.sin((t - self.hop_at) / 0.5 * math.pi) * 6)
        if mood == "hungry":
            h = 12
        left, top = x - w // 2, y - h
        # feet
        step = int(t * 8) % 2 if walking else 0
        draw.rectangle((x - 5, y - 1 - step, x - 3, y), fill=dark)
        draw.rectangle((x + 3, y - 1 - (1 - step if walking else 0), x + 5, y), fill=dark)
        # body: a round blob, top leaning when dancing
        draw.ellipse((left, top, left + w, y - 1), fill=color)
        if tilt:
            draw.ellipse((left + tilt, top, left + w + tilt, top + h // 2 + 1), fill=color)
        draw.line((left + 4 + tilt, top + 1, left + w - 5 + tilt, top + 1), fill=dim(color, 1.0, 0))
        hl = tuple(min(255, c + 70) for c in color)
        draw.point((left + 4 + tilt, top + 3), fill=hl)
        # face
        look = self.facing if walking else (round(math.sin(t * 0.4)) if mood == "happy" else 0)
        ex, ey = x + tilt + look, top + h // 2 - 1
        blink = (t % 4.3) < 0.15
        eye_white, pupil = (250, 250, 250), (20, 20, 30)
        if mood == "sleep":
            for cx in (ex - 4, ex + 3):
                draw.line((cx - 1, ey + 1, cx + 1, ey + 1), fill=pupil)
        elif mood == "love":
            for cx in (ex - 4, ex + 3):  # happy closed eyes ^ ^
                draw.point((cx - 1, ey + 1), fill=pupil)
                draw.point((cx, ey), fill=pupil)
                draw.point((cx + 1, ey + 1), fill=pupil)
        elif blink:
            for cx in (ex - 4, ex + 3):
                draw.line((cx - 1, ey + 1, cx + 1, ey + 1), fill=pupil)
        else:
            for cx in (ex - 4, ex + 3):
                draw.rectangle((cx - 1, ey - 1, cx + 1, ey + 1), fill=eye_white)
                droop = 1 if mood == "hungry" else 0
                draw.point((cx + max(-1, min(1, look)), ey + droop), fill=pupil)
                if mood == "hungry":
                    draw.line((cx - 1, ey - 1, cx + 1, ey - 1), fill=dark)  # sad lids
        cheek = (255, 120, 150)
        draw.point((ex - 7, ey + 3), fill=cheek)
        draw.point((ex + 6, ey + 3), fill=cheek)
        my = ey + 4
        if mood == "eat":
            chew = int(t * 6) % 2
            draw.rectangle((ex - 1, my - chew, ex + 1, my + 1), fill=(60, 10, 20))
        elif mood == "hungry":
            draw.point((ex - 1, my + 1), fill=pupil)
            draw.line((ex, my, ex + 1, my), fill=pupil)
            draw.point((ex + 2, my + 1), fill=pupil)
        elif mood == "sleep":
            draw.point((ex, my), fill=dark)
        elif mood in ("dance", "love", "happy"):
            draw.point((ex - 1, my), fill=pupil)
            draw.line((ex, my + 1, ex + 1, my + 1), fill=pupil)
            draw.point((ex + 2, my), fill=pupil)
        else:
            draw.line((ex - 1, my, ex + 1, my), fill=pupil)

        # what goes with the mood
        if mood == "sleep":
            for i in range(3):
                phase = (t * 0.35 + i / 3) % 1.0
                zx = x + 6 + int(phase * 8)
                zy = top - 2 - int(phase * 16)
                v = int(200 * (1 - phase))
                _sprite(draw, zx, zy, _Z, {"x": (v, v, min(255, v + 40))})
        elif mood == "dance":
            for i in range(2):
                phase = (t * 0.5 + i / 2) % 1.0
                nx = x + (-14 if i else 10) + round(math.sin(t * 3 + i) * 2)
                ny = top - int(phase * 14)
                v = 1 - phase
                c = tuple(int(c * v) for c in ((255, 220, 90) if i else (120, 220, 255)))
                _sprite(draw, nx, ny, _NOTE, {"x": c})
        elif mood == "love":
            for i in range(3):
                phase = ((t - (ctx.state.pet.event[1] if ctx.state.pet and ctx.state.pet.event else 0)) * 0.6 + i / 3) % 1.0
                hx = x - 10 + i * 8 + round(math.sin(t * 2 + i) * 1.5)
                hy = top - 2 - int(phase * 14)
                v = 1 - phase * 0.8
                _sprite(draw, hx, hy, _HEART, {"x": (int(255 * v), int(70 * v), int(120 * v))})
        elif mood == "eat":
            pet = ctx.state.pet
            p = (t - pet.event[1]) / 4.5 if pet and pet.event else 0.5
            bites = min(3, int(p * 4))
            ax = x + (9 if self.facing > 0 else -14)
            rows = [r[:5 - bites] + "." * bites if 1 <= j else r for j, r in enumerate(_APPLE)]
            _sprite(draw, ax, y - 6, rows, {"r": (220, 40, 40), "g": (60, 170, 60)})
        elif mood == "hungry":
            bx, by = x + 7, top - 13
            draw.ellipse((bx, by, bx + 12, by + 9), fill=(230, 230, 235))
            draw.point((bx + 1, by + 11), fill=(230, 230, 235))
            draw.point((bx - 1, by + 13), fill=(230, 230, 235))
            _sprite(draw, bx + 4, by + 2, _APPLE, {"r": (220, 40, 40), "g": (60, 170, 60)})
        elif mood == "rain":
            ux = x
            draw.chord((ux - 11, top - 9, ux + 11, top + 5), 180, 360, fill=(220, 50, 70))
            for i in range(-9, 10, 6):
                draw.point((ux + i, top - 2), fill=(160, 30, 50))
            draw.line((ux, top - 2, ux, top + 3), fill=(200, 200, 200))
            for i in range(5):
                rx = (i * 13 + int(t * 9)) % 64
                ry = (i * 11 + int(t * 40)) % FLOOR
                if not (ux - 11 <= rx <= ux + 11 and ry > top - 9):
                    draw.line((rx, ry, rx, ry + 1), fill=(70, 120, 220))
        elif mood == "cold":
            sy = top + h - 6
            draw.rectangle((left + 2, sy, left + w - 2, sy + 2), fill=(210, 40, 50))
            draw.rectangle((x + 2, sy + 2, x + 4, sy + 6), fill=(210, 40, 50))
            if int(t * 10) % 7 == 0:  # shiver
                self.x += 0.3 * (1 if int(t * 20) % 2 else -1)
        elif mood == "hot":
            draw.point((left + w - 1, top + 2), fill=(120, 190, 255))
            draw.line((left + w - 1, top + 3, left + w, top + 4), fill=(120, 190, 255))
