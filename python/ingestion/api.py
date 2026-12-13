"""Load attendance from the API into raw, with a watermark on ModifiedAt (03-etl.md § 4, DEC-15).

Window: modified_since = the watermark (exclusive), modified_until = AsOfDate 23:59:59.999 (inclusive).
The first run starts from 1900-01-01. A repeat inside the same batch asks for the same window again,
from the watermark's PreviousValue (DEC-27). All pages are fetched first; the received count must
equal total_records. Then one transaction replaces this batch's raw rows and moves the watermark,
so the watermark never moves without its rows.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, time

import pyodbc
import requests

from ingestion.feeds import ATTENDANCE_COLUMNS, maybe_fail
from ingestion.files import insert_rows

log = logging.getLogger("edw.ingestion.api")
SOURCE = "attendance"
STEP = "ExtractAttendance"
START = datetime(1900, 1, 1)
PAGE_SIZE = 5000


class ExtractError(RuntimeError):
    """The API answer didn't add up."""


@dataclass
class ApiStats:
    rows_in: int        # total_records reported by the API
    rows_out: int       # rows written to raw
    window: tuple[datetime, datetime]


def window_for(cur: pyodbc.Cursor, batch_id: int, as_of: date) -> tuple[datetime, datetime]:
    row = cur.execute("SELECT WatermarkValue, PreviousValue, UpdatedBatchID FROM etl.Watermark WHERE SourceName = ?;",
                      SOURCE).fetchone()
    if row is None:
        since = START
    elif row.UpdatedBatchID == batch_id:
        since = row.PreviousValue
    else:
        since = row.WatermarkValue
    return since, datetime.combine(as_of, time(23, 59, 59, 999000))


def _iso(d: datetime) -> str:
    return d.isoformat(timespec="milliseconds")


def fetch(api_url: str, since: datetime, until: datetime, session: requests.Session | None = None) -> tuple[list[dict], int]:
    s = session or requests.Session()
    params = {"modified_since": _iso(since), "modified_until": _iso(until), "page_size": PAGE_SIZE}
    records: list[dict] = []
    page, total, pages = 1, None, 1
    while page <= pages:
        r = s.get(f"{api_url.rstrip('/')}/attendance", params={**params, "page": page}, timeout=60)
        r.raise_for_status()
        body = r.json()
        if total is None:
            total, pages = body["total_records"], body["total_pages"]
        elif body["total_records"] != total:
            raise ExtractError(f"total_records changed while paging: {total} then {body['total_records']}.")
        records.extend(body["records"])
        page += 1
    if len(records) != (total or 0):
        raise ExtractError(f"Received {len(records)} records; the API reported {total}.")
    return records, total or 0


def extract_attendance(conn: pyodbc.Connection, batch_id: int, as_of: date, api_url: str) -> ApiStats:
    """`conn` must have autocommit off."""
    cur = conn.cursor()
    since, until = window_for(cur, batch_id, as_of)
    conn.commit()
    records, total = fetch(api_url, since, until)
    source = f"/attendance?modified_since={_iso(since)}&modified_until={_iso(until)}"
    log.info("Attendance window %s to %s: %d records", _iso(since), _iso(until), total)

    rows = [(batch_id, source, i, *[rec.get(c) for c in ATTENDANCE_COLUMNS]) for i, rec in enumerate(records, start=1)]
    try:
        cur.execute("DELETE raw.Attendance WHERE BatchID = ?;", batch_id)
        cols = ", ".join(ATTENDANCE_COLUMNS)
        insert_rows(cur, f"INSERT raw.Attendance (BatchID, SourceFile, SourceRowNumber, {cols}) "
                         f"VALUES ({', '.join('?' * (3 + len(ATTENDANCE_COLUMNS)))});", rows, len(ATTENDANCE_COLUMNS))
        maybe_fail(STEP)  # fault injection: rows written, watermark not moved, nothing committed
        cur.execute("""
            MERGE etl.Watermark AS t
            USING (SELECT ? AS SourceName, ? AS NewValue, ? AS Since, ? AS BatchID) AS s
            ON t.SourceName = s.SourceName
            WHEN MATCHED THEN UPDATE SET
                t.PreviousValue = CASE WHEN t.UpdatedBatchID = s.BatchID THEN t.PreviousValue ELSE t.WatermarkValue END,
                t.WatermarkValue = s.NewValue, t.UpdatedBatchID = s.BatchID, t.UpdatedAt = SYSUTCDATETIME()
            WHEN NOT MATCHED THEN INSERT (SourceName, WatermarkValue, PreviousValue, UpdatedBatchID)
                VALUES (s.SourceName, s.NewValue, s.Since, s.BatchID);""",
                    SOURCE, until, since, batch_id)
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return ApiStats(total, len(rows), (since, until))
