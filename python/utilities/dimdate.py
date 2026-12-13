"""Fill dw.DimDate from the generator's calendar (02-data-model.md § 3.1). Called by the deploy script.

Covers 2025-07-01 to 2026-06-30. School days, holidays and test windows come from
datasets/generator_config.yaml, the calendar's only home, so the warehouse and the sources agree.
"""
from __future__ import annotations

from datetime import date, timedelta

import pyodbc
import yaml

from generator.school_calendar import build_calendar
from utilities.config import REPO_ROOT

CONFIG = REPO_ROOT / "datasets" / "generator_config.yaml"
FIRST, LAST = date(2025, 7, 1), date(2026, 6, 30)


def date_rows() -> list[tuple]:
    cfg = yaml.safe_load(CONFIG.read_text())["calendar"]
    cal = build_calendar(cfg)
    school_days = set(cal.days)
    holidays: dict[date, str] = {}
    for start, end, name in cfg["holidays"]:
        d = start
        while d <= end:
            holidays[d] = name
            d += timedelta(days=1)
    rows, d = [], FIRST
    while d <= LAST:
        window = next((w for w, (a, b) in cal.test_windows.items() if a <= d <= b), None)
        year0 = d.year if d.month >= 7 else d.year - 1
        rows.append((int(d.strftime("%Y%m%d")), d, d.year, (d.month - 1) // 3 + 1, d.month, d.strftime("%B"), d.day,
                     d.isoweekday(), d.strftime("%A"), int(d.weekday() >= 5), f"{year0}-{(year0 + 1) % 100:02d}",
                     int(d in school_days), int(d in holidays), holidays.get(d), window))
        d += timedelta(days=1)
    return rows


def seed_dim_date(cur: pyodbc.Cursor) -> int:
    rows = date_rows()
    cur.execute("IF OBJECT_ID('tempdb..#d') IS NOT NULL DROP TABLE #d;")
    cur.execute("SELECT TOP (0) * INTO #d FROM dw.DimDate;")
    cur.fast_executemany = True
    cur.executemany("INSERT #d VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);", rows)
    cur.fast_executemany = False
    cur.execute("""
        MERGE dw.DimDate AS t USING #d AS s ON t.DateKey = s.DateKey
        WHEN MATCHED THEN UPDATE SET t.[Date] = s.[Date], t.[Year] = s.[Year], t.[Quarter] = s.[Quarter], t.[Month] = s.[Month],
            t.[MonthName] = s.[MonthName], t.DayOfMonth = s.DayOfMonth, t.[DayOfWeek] = s.[DayOfWeek], t.[DayName] = s.[DayName],
            t.IsWeekend = s.IsWeekend, t.SchoolYear = s.SchoolYear, t.IsSchoolDay = s.IsSchoolDay, t.IsHoliday = s.IsHoliday,
            t.HolidayName = s.HolidayName, t.TestWindow = s.TestWindow
        WHEN NOT MATCHED THEN INSERT VALUES (s.DateKey, s.[Date], s.[Year], s.[Quarter], s.[Month], s.[MonthName], s.DayOfMonth,
            s.[DayOfWeek], s.[DayName], s.IsWeekend, s.SchoolYear, s.IsSchoolDay, s.IsHoliday, s.HolidayName, s.TestWindow);""")
    cur.execute("DROP TABLE #d;")
    return len(rows)
