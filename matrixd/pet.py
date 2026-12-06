"""The pixel pet: what it needs and how it feels (drawn by screens/pet.py).

It gets hungry over the day (feed it in the web UI), loves being petted, sleeps at night,
dances while and after music plays, takes out its umbrella when it rains and wears a scarf
in the cold. It never dies or gets ill: at worst it is hungry and a little sad.
"""

from __future__ import annotations

import time
from typing import Callable

from .keep import Keep

HUNGRY_AFTER_S = 8 * 3600  # it asks for food after this long
STARVING_AFTER_S = 20 * 3600
EVENT_S = 4.5  # eating or being petted shows this long
DANCE_AFTER_MUSIC_S = 3 * 60  # still dancing a while after the music stopped
RAINY = {"rainy", "pouring", "lightning-rainy", "snowy-rainy"}


class Pet:
    def __init__(self, keep: Keep, wall: Callable[[], float] = time.time,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.keep = keep
        self.wall = wall
        self.clock = clock
        d = keep.section("pet")
        now = wall()
        d.setdefault("born", now)
        d.setdefault("fed", now)
        d.setdefault("petted", 0.0)
        d.setdefault("meals", 0)
        d.setdefault("pets", 0)
        self.event: tuple[str, float] | None = None  # ("eat" | "love", monotonic start)

    @property
    def data(self) -> dict:
        return self.keep.section("pet")

    def hunger(self) -> float:
        """0 just fed .. 1 very hungry."""
        return max(0.0, min(1.0, (self.wall() - self.data["fed"]) / STARVING_AFTER_S))

    def hungry(self) -> bool:
        return self.wall() - self.data["fed"] >= HUNGRY_AFTER_S

    def feed(self) -> None:
        self.data["fed"] = self.wall()
        self.data["meals"] = int(self.data.get("meals", 0)) + 1
        self.event = ("eat", self.clock())
        self.keep.save()

    def pet(self) -> None:
        self.data["petted"] = self.wall()
        self.data["pets"] = int(self.data.get("pets", 0)) + 1
        self.event = ("love", self.clock())
        self.keep.save()

    def current_event(self, mono: float) -> str | None:
        if self.event and mono - self.event[1] < EVENT_S:
            return self.event[0]
        return None

    def mood(self, *, mono: float, hour: float, asleep_hours: tuple[float, float], weather: dict,
             raining: bool, music_ago: float | None) -> str:
        """eat | love | sleep | dance | rain | hungry | cold | hot | happy."""
        ev = self.current_event(mono)
        if ev:
            return ev
        s, e = asleep_hours
        if (s <= hour or hour < e) if s > e else (s <= hour < e):
            return "sleep"
        if music_ago is not None and music_ago < DANCE_AFTER_MUSIC_S:
            return "dance"
        if raining or weather.get("condition") in RAINY:
            return "rain"
        if self.hungry():
            return "hungry"
        temp = weather.get("temp")
        if temp is not None and temp < 3:
            return "cold"
        if temp is not None and temp > 27:
            return "hot"
        return "happy"

    def summary(self) -> dict:
        d = self.data
        days = int((self.wall() - d["born"]) // 86400)
        return {"hunger": round(self.hunger(), 2), "hungry": self.hungry(), "fed": d["fed"], "age_days": days,
                "meals": int(d.get("meals", 0)), "pets": int(d.get("pets", 0))}
