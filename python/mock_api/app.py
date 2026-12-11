"""Attendance API (01-sources.md § 2.2).

    GET /attendance?date_from=&date_to=&modified_since=&modified_until=&page=&page_size=
    GET /health

The app is built for one `as_of`, fixed at start-up: it never serves a record whose ModifiedAt is
after it (DEC-04). A date means the end of that day. Tests and the runner start one app per as_of.

Records are served exactly as the store holds them, as text; a blank field is served as null.
Order is ModifiedAt, then AttendanceRecordID. Two identical records (a planted DUPLICATE) keep
their store order, so paging is stable and each record appears once.
"""
from __future__ import annotations

import bisect
import csv
import math
from datetime import date, datetime, time
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI, Query

FIELDS = ["AttendanceRecordID", "StudentID", "SchoolID", "AttendanceDate", "Status", "ModifiedAt"]
MAX_PAGE_SIZE = 5000
END_OF_DAY = time(23, 59, 59, 999000)


def as_of_limit(value: date | datetime | str) -> datetime:
    """The last moment served: a date means its end of day (23:59:59.999)."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value) if "T" in value or " " in value else date.fromisoformat(value)
    if isinstance(value, datetime):
        return value
    return datetime.combine(value, END_OF_DAY)


class AttendanceStore:
    def __init__(self, path: Path, as_of: date | datetime | str):
        self.as_of = as_of_limit(as_of)
        rows = []
        with path.open(newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            if next(reader) != FIELDS:
                raise ValueError(f"{path} doesn't have the attendance columns {FIELDS}.")
            for rec in reader:
                modified = datetime.fromisoformat(rec[5])
                if modified <= self.as_of:
                    rows.append((modified, rec[0], rec))
        rows.sort(key=lambda r: (r[0], r[1]))  # stable: duplicates keep store order
        self.modified = [r[0] for r in rows]
        self.records = [{k: (v if v != "" else None) for k, v in zip(FIELDS, r[2])} for r in rows]

    @lru_cache(maxsize=32)
    def select(self, date_from: date | None, date_to: date | None,
               modified_since: datetime | None, modified_until: datetime | None) -> tuple[int, ...]:
        """Positions of matching records, in serving order. Cached, because a loader pages one filter."""
        lo = bisect.bisect_right(self.modified, modified_since) if modified_since else 0
        hi = bisect.bisect_right(self.modified, modified_until) if modified_until else len(self.modified)
        if date_from is None and date_to is None:
            return tuple(range(lo, hi))
        dfrom = date_from.isoformat() if date_from else None
        dto = date_to.isoformat() if date_to else None
        out = []
        for i in range(lo, hi):
            d = self.records[i]["AttendanceDate"]
            # A record with no date can't match a date filter (ISO dates compare correctly as text).
            if d is None or (dfrom and d < dfrom) or (dto and d > dto):
                continue
            out.append(i)
        return tuple(out)


def create_app(store_path: Path, as_of: date | datetime | str) -> FastAPI:
    store = AttendanceStore(store_path, as_of)
    app = FastAPI(title="EDW attendance API", version="1.0")

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "as_of": store.as_of.isoformat(timespec="milliseconds"),
                "records": len(store.records)}

    @app.get("/attendance")
    def attendance(
        date_from: date | None = None,
        date_to: date | None = None,
        modified_since: datetime | None = Query(None, description="exclusive"),
        modified_until: datetime | None = Query(None, description="inclusive"),
        page: int = Query(1, ge=1),
        page_size: int = Query(1000, ge=1, le=MAX_PAGE_SIZE),
    ) -> dict:
        positions = store.select(date_from, date_to, _naive(modified_since), _naive(modified_until))
        total = len(positions)
        start = (page - 1) * page_size
        return {
            "page": page,
            "page_size": page_size,
            "total_records": total,
            "total_pages": math.ceil(total / page_size),
            "records": [store.records[i] for i in positions[start:start + page_size]],
        }

    return app


def _naive(value: datetime | None) -> datetime | None:
    """ModifiedAt in the store has no time zone; a time zone in a query is dropped, not converted."""
    return value.replace(tzinfo=None) if value is not None and value.tzinfo else value
