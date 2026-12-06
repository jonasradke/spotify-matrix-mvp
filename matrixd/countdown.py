"""Countdowns to dates set in the web UI (idle.countdowns)."""

from __future__ import annotations

from datetime import date


def _next(d: date, today: date, yearly: bool) -> date | None:
    if not yearly:
        return d if d >= today else None
    for year in (today.year, today.year + 1):
        try:
            nxt = d.replace(year=year)
        except ValueError:  # 29 February
            nxt = date(year, 3, 1)
        if nxt >= today:
            return nxt
    return None


def upcoming(items: list, today: date) -> list[dict]:
    """The countdowns still ahead (today included), soonest first: name, icon, days, date."""
    out = []
    for c in items:
        try:
            d = date.fromisoformat(c["date"])
        except (KeyError, ValueError):
            continue
        nxt = _next(d, today, c.get("yearly", False))
        if nxt is not None:
            out.append({"name": c["name"], "icon": c["icon"], "days": (nxt - today).days, "date": nxt.isoformat()})
    return sorted(out, key=lambda c: c["days"])


def days_text(days: int) -> str:
    return "Heute!" if days == 0 else ("Morgen" if days == 1 else f"{days} Tage")
