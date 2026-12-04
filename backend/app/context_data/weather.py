"""Public weather as display context (the brief's optional "rainfall context").

It is shown beside a DMA's evidence so an operator can judge whether rain or heat might
explain reports or demand. It is never an input to any role, to fusion or to the rank: the
data pack's readings are synthetic and would not line up with real weather.
"""

import csv
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any

SOURCE = "Open-Meteo Historical Weather API, CC BY 4.0"
_FILE = Path(__file__).with_name("weather_dhaka.csv")


@lru_cache
def _days() -> dict[date, dict[str, float | None]]:
    out: dict[date, dict[str, float | None]] = {}
    with _FILE.open(encoding="utf-8") as handle:
        rows = csv.DictReader(line for line in handle if not line.startswith("#"))
        for row in rows:
            out[date.fromisoformat(row["date"])] = {
                "rain_mm": float(row["rain_mm"]) if row["rain_mm"] else None,
                "temp_max_c": float(row["temp_max_c"]) if row["temp_max_c"] else None,
            }
    return out


def series(start: date, end: date) -> list[dict[str, Any]]:
    days = _days()
    out = []
    day = start
    while day <= end:
        if day in days:
            out.append({"date": day.isoformat(), **days[day]})
        day += timedelta(days=1)
    return out


def context_for(day: date) -> dict[str, Any] | None:
    """Rain on the day and over the three days up to it, and that day's maximum temperature."""
    days = _days()
    if day not in days:
        return None
    recent = [
        days[d]["rain_mm"] or 0.0 for d in (day - timedelta(days=n) for n in range(3)) if d in days
    ]
    return {
        "date": day.isoformat(),
        "rain_mm": days[day]["rain_mm"],
        "rain_3d_mm": round(sum(recent), 1),
        "temp_max_c": days[day]["temp_max_c"],
        "source": SOURCE,
        "context_only": True,
    }
