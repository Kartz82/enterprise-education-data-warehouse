"""School calendar from the generator config: school days, holidays and test windows."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta


class CalendarError(ValueError):
    """The configured calendar contradicts itself."""


@dataclass(frozen=True)
class SchoolCalendar:
    days: tuple[date, ...]                         # school days, in order
    test_windows: dict[str, tuple[date, date]]     # name -> (first, last), in config order

    @property
    def first_day(self) -> date:
        return self.days[0]

    @property
    def last_day(self) -> date:
        return self.days[-1]

    def window_days(self, name: str) -> list[date]:
        start, end = self.test_windows[name]
        return [d for d in self.days if start <= d <= end]


def build_calendar(cfg: dict) -> SchoolCalendar:
    first, last = cfg["first_day"], cfg["last_day"]
    holidays: set[date] = set()
    for start, end, *_ in cfg["holidays"]:  # [from, to, name]
        d = start
        while d <= end:
            holidays.add(d)
            d += timedelta(days=1)

    days = []
    d = first
    while d <= last:
        if d.weekday() < 5 and d not in holidays:
            days.append(d)
        d += timedelta(days=1)

    if not days or days[0] != first or days[-1] != last:
        raise CalendarError(f"first_day {first} and last_day {last} must both be school days.")
    if len(days) != cfg["school_days"]:
        raise CalendarError(f"Calendar gives {len(days)} school days; config says {cfg['school_days']}.")

    windows = {name: (w[0], w[1]) for name, w in cfg["test_windows"].items()}
    cal = SchoolCalendar(days=tuple(days), test_windows=windows)
    for name in windows:
        if not cal.window_days(name):
            raise CalendarError(f"Test window {name} has no school days.")
    return cal
