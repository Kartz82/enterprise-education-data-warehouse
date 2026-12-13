"""Load CSV drops into raw, with the file manifest (03-etl.md § 4) and malformed-line quarantine (DEC-18).

For each visible file (drop date <= the batch's AsOfDate), in drop-date order:

| Situation                                              | Action                                         |
|--------------------------------------------------------|------------------------------------------------|
| Same name and SHA-256 loaded by an earlier batch       | Ignored, no new manifest row                   |
| Same name and SHA-256 loaded by this batch (re-run)    | Reloaded: this batch's rows for it are replaced |
| Same name, different SHA-256                           | Loaded again as a correction (DEC-16)          |
| New name, content identical to a loaded file           | Manifest row SkippedDuplicate, not loaded       |
| Otherwise                                              | Loaded                                         |

Each file is one transaction: raw rows, MALFORMED_ROW quarantine rows and the manifest row commit together.
"""
from __future__ import annotations

import csv
import hashlib
import json
import logging
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pyodbc

from ingestion.feeds import FileFeed, drop_date, maybe_fail

log = logging.getLogger("edw.ingestion.files")
CHUNK = 20_000


@dataclass
class ExtractStats:
    rows_in: int = 0        # data lines in the files this batch loaded
    rows_out: int = 0       # rows written to raw
    rejected: int = 0       # malformed lines quarantined
    files_loaded: int = 0
    files_skipped: int = 0  # already loaded earlier, or SkippedDuplicate


def visible_files(feed: FileFeed, landing: Path, as_of: date) -> list[tuple[date, Path]]:
    files = [(drop_date(p.name), p) for p in landing.glob(f"{feed.prefix}*.csv")]
    return sorted((d, p) for d, p in files if d <= as_of)


def parse(feed: FileFeed, path: Path) -> tuple[list[tuple], list[tuple[int, str]], int]:
    """Split a file into raw rows (line number, values...) and malformed lines (line number, text)."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or next(csv.reader([lines[0]])) != list(feed.columns):
        raise ValueError(f"{path.name}: header doesn't match the {feed.source} columns {list(feed.columns)}.")
    good, bad = [], []
    for n, line in enumerate(lines[1:], start=2):
        fields = next(csv.reader([line]), [])
        if len(fields) != len(feed.columns):
            bad.append((n, line))
        else:
            good.append((n, *[v if v != "" else None for v in fields]))
    return good, bad, len(lines) - 1


def extract_files(conn: pyodbc.Connection, feed: FileFeed, batch_id: int, as_of: date, landing: Path) -> ExtractStats:
    """Load every visible file of one feed. `conn` must have autocommit off."""
    stats = ExtractStats()
    cur = conn.cursor()
    files = visible_files(feed, landing, as_of)
    failed_once = False
    for n_file, (dropped, path) in enumerate(files):
        data = path.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        same = cur.execute("SELECT BatchID, Status FROM etl.FileManifest WHERE FileName = ? AND FileHashSHA256 = ?;",
                           path.name, sha).fetchone()
        if same and same.BatchID != batch_id:
            stats.files_skipped += 1
            continue
        if same and same.Status == "SkippedDuplicate":
            stats.files_skipped += 1
            continue
        if not same:
            twin = cur.execute("SELECT TOP (1) FileName FROM etl.FileManifest WHERE FileHashSHA256 = ? AND Status = 'Loaded';",
                               sha).fetchone()
            if twin:
                cur.execute("INSERT etl.FileManifest (SourceName, FileName, FileHashSHA256, FileSizeBytes, [RowCount], DropDate, Status, BatchID) "
                            "VALUES (?, ?, ?, ?, ?, ?, 'SkippedDuplicate', ?);",
                            feed.source, path.name, sha, len(data), max(data.count(b"\n") - 1, 0), dropped, batch_id)
                conn.commit()
                log.info("%s: same content as %s, skipped", path.name, twin.FileName)
                stats.files_skipped += 1
                continue

        good, bad, n_lines = parse(feed, path)
        try:
            # Re-running inside the same batch replaces this batch's rows for the file (idempotent).
            cur.execute(f"DELETE raw.{feed.entity} WHERE BatchID = ? AND SourceFile = ?;", batch_id, path.name)
            cur.execute("DELETE dq.Quarantine WHERE BatchID = ? AND RuleCode = ? AND LEFT(RecordKey, ?) = ?;",
                        batch_id, f"{feed.code}_MALFORMED_ROW", len(path.name) + 1, path.name + ":")
            _insert_raw(cur, feed, batch_id, path.name, good)
            if n_file == len(files) - 1:
                failed_once = True
                maybe_fail(feed.step)  # fault injection: earlier files committed, this one written, not committed
            if bad:
                cur.executemany(
                    "INSERT dq.Quarantine (BatchID, Entity, RawRowID, RecordKey, RecordDate, RuleCode, Reason, Disposition, PayloadJson) "
                    "VALUES (?, ?, NULL, ?, ?, ?, ?, 'Rejected', ?);",
                    [(batch_id, feed.entity, f"{path.name}:{n}", dropped, f"{feed.code}_MALFORMED_ROW",
                      f"Line has {len(next(csv.reader([line]), []))} fields; expected {len(feed.columns)}",
                      json.dumps({"SourceFile": path.name, "SourceRowNumber": n, "Line": line}))
                     for n, line in bad])
            if same:
                cur.execute("UPDATE etl.FileManifest SET [RowCount] = ?, FileSizeBytes = ?, LoadedAt = SYSUTCDATETIME() "
                            "WHERE FileName = ? AND FileHashSHA256 = ?;", n_lines, len(data), path.name, sha)
            else:
                cur.execute("INSERT etl.FileManifest (SourceName, FileName, FileHashSHA256, FileSizeBytes, [RowCount], DropDate, Status, BatchID) "
                            "VALUES (?, ?, ?, ?, ?, ?, 'Loaded', ?);",
                            feed.source, path.name, sha, len(data), n_lines, dropped, batch_id)
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        stats.files_loaded += 1
        stats.rows_in += n_lines
        stats.rows_out += len(good)
        stats.rejected += len(bad)

    # Lines of files loaded earlier in this batch (a resumed or repeated extract) count too.
    totals = cur.execute(
        "SELECT ISNULL(SUM([RowCount]), 0) FROM etl.FileManifest WHERE BatchID = ? AND SourceName = ? AND Status = 'Loaded';",
        batch_id, feed.source).fetchone()[0]
    stats.rows_in = totals
    stats.rows_out = cur.execute(f"SELECT COUNT_BIG(*) FROM raw.{feed.entity} WHERE BatchID = ?;", batch_id).fetchone()[0]
    stats.rejected = cur.execute("SELECT COUNT(*) FROM dq.Quarantine WHERE BatchID = ? AND RuleCode = ?;",
                                 batch_id, f"{feed.code}_MALFORMED_ROW").fetchone()[0]
    _rule_result(cur, batch_id, f"{feed.code}_MALFORMED_ROW", stats.rows_out + stats.rejected, stats.rejected)
    if not failed_once:
        maybe_fail(feed.step)  # every file was already loaded: fail before the rule result commits
    conn.commit()
    return stats


def _insert_raw(cur: pyodbc.Cursor, feed: FileFeed, batch_id: int, source: str, rows: list[tuple]) -> None:
    if not rows:
        return
    cols = ", ".join(feed.columns)
    marks = ", ".join("?" * (3 + len(feed.columns)))
    sql = f"INSERT raw.{feed.entity} (BatchID, SourceFile, SourceRowNumber, {cols}) VALUES ({marks});"
    insert_rows(cur, sql, [(batch_id, source, *r) for r in rows], len(feed.columns))


def insert_rows(cur: pyodbc.Cursor, sql: str, rows: list[tuple], n_text: int) -> None:
    """Bulk insert with fixed parameter types, so a NULL in the first row doesn't confuse the driver."""
    cur.fast_executemany = True
    cur.setinputsizes([(pyodbc.SQL_INTEGER, 0, 0), (pyodbc.SQL_WVARCHAR, 260, 0), (pyodbc.SQL_INTEGER, 0, 0)]
                      + [(pyodbc.SQL_WVARCHAR, 200, 0)] * n_text)
    for i in range(0, len(rows), CHUNK):
        cur.executemany(sql, rows[i:i + CHUNK])
    cur.fast_executemany = False
    cur.setinputsizes(None)


def _rule_result(cur: pyodbc.Cursor, batch_id: int, rule: str, checked: int, failed: int) -> None:
    cur.execute("DELETE dq.RuleResult WHERE BatchID = ? AND RuleCode = ?;", batch_id, rule)
    cur.execute("INSERT dq.RuleResult (BatchID, RuleCode, RowsChecked, RowsFailed) VALUES (?, ?, ?, ?);",
                batch_id, rule, checked, failed)
