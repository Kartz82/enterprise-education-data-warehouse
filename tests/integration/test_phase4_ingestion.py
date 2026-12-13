"""Phase 4: loaders into raw (04-test-plan.md § 2)."""
import csv
import shutil
from datetime import date

import pytest

from it_helpers import LAST_DAY, fresh_db
from ingestion.api import extract_attendance
from ingestion.feeds import FILE_FEEDS
from ingestion.files import extract_files
from mock_api.serve import ApiServer
from utilities.db import connect

pytestmark = pytest.mark.integration
SCHOOLS = FILE_FEEDS["schools"]


def start_batch(conn, kind: str, as_of: date) -> int:
    cur = conn.cursor()
    cur.execute("DECLARE @b int; EXEC etl.usp_StartBatch @BatchType = ?, @AsOfDate = ?, @BatchID = @b OUTPUT;", kind, as_of)
    batch = cur.fetchone()[0]
    while cur.nextset():
        pass
    return batch


def end_batch(conn, batch: int) -> None:
    conn.cursor().execute("EXEC etl.usp_EndBatch @BatchID = ?, @Status = 'Succeeded';", batch)


def write_schools(path, rows):
    with path.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(SCHOOLS.columns)
        w.writerows(rows)


def manifest(conn):
    return conn.cursor().execute("SELECT FileName, Status, BatchID FROM etl.FileManifest ORDER BY FileID;").fetchall()


def test_file_manifest_rules(tmp_path):
    """Each situation in 03-etl.md § 4 gives the action in that table."""
    landing = tmp_path / "landing"
    landing.mkdir()
    settings = fresh_db("P4Files", landing)
    a = [["SCH01", "Alpha School", "Elementary", "North", "Pat Lee", "2025-08-25"]]
    write_schools(landing / "schools_20250825.csv", a)
    write_schools(landing / "schools_20251001.csv", [r[:5] + ["2025-10-01"] for r in a])  # dropped later

    with connect(settings, autocommit=True) as ctl, connect(settings) as conn:
        # New file → Loaded. A file dropped after AsOfDate isn't visible.
        b1 = start_batch(ctl, "Full", date(2025, 8, 25))
        s = extract_files(conn, SCHOOLS, b1, date(2025, 8, 25), landing)
        end_batch(ctl, b1)
        assert (s.files_loaded, s.rows_out) == (1, 1)
        assert [tuple(r) for r in manifest(ctl)] == [("schools_20250825.csv", "Loaded", b1)]

        # Same name, same SHA-256 in a later batch → ignored, no new manifest row.
        b2 = start_batch(ctl, "Incremental", date(2025, 8, 26))
        s = extract_files(conn, SCHOOLS, b2, date(2025, 8, 26), landing)
        assert (s.files_loaded, s.files_skipped) == (0, 1)
        assert len(manifest(ctl)) == 1

        # New name, content identical to a loaded file → SkippedDuplicate, not loaded.
        shutil.copy(landing / "schools_20250825.csv", landing / "schools_20250826.csv")
        s = extract_files(conn, SCHOOLS, b2, date(2025, 8, 26), landing)
        end_batch(ctl, b2)
        assert s.files_loaded == 0
        assert tuple(manifest(ctl)[-1]) == ("schools_20250826.csv", "SkippedDuplicate", b2)
        assert ctl.cursor().execute("SELECT COUNT(*) FROM raw.School WHERE BatchID = ?;", b2).fetchone()[0] == 0

        # Same name, different SHA-256 → loaded again as a correction (DEC-16).
        write_schools(landing / "schools_20250825.csv", [a[0][:4] + ["Sam Diaz", "2025-08-25"]])
        b3 = start_batch(ctl, "Incremental", date(2025, 8, 27))
        s = extract_files(conn, SCHOOLS, b3, date(2025, 8, 27), landing)
        end_batch(ctl, b3)
        assert s.files_loaded == 1
        rows = manifest(ctl)
        assert [tuple(r) for r in rows if r.FileName == "schools_20250825.csv"] == \
               [("schools_20250825.csv", "Loaded", b1), ("schools_20250825.csv", "Loaded", b3)]
        assert ctl.cursor().execute("SELECT PrincipalName FROM raw.School WHERE BatchID = ?;", b3).fetchone()[0] == "Sam Diaz"

        # The later drop becomes visible once AsOfDate reaches its drop date.
        b4 = start_batch(ctl, "Incremental", date(2025, 10, 1))
        s = extract_files(conn, SCHOOLS, b4, date(2025, 10, 1), landing)
        end_batch(ctl, b4)
        assert s.files_loaded == 1 and tuple(manifest(ctl)[-1])[:2] == ("schools_20251001.csv", "Loaded")


def test_watermark_window(small_world):
    """The second incremental call asks for exactly the window after the first."""
    settings = fresh_db("P4Watermark", small_world["landing"])
    store = small_world["store"]
    d1, d2 = date(2025, 10, 31), date(2025, 12, 19)
    with connect(settings, autocommit=True) as ctl, connect(settings) as conn:
        b1 = start_batch(ctl, "Full", d1)
        with ApiServer(store, d1) as url:
            s1 = extract_attendance(conn, b1, d1, url)
        end_batch(ctl, b1)
        b2 = start_batch(ctl, "Incremental", d2)
        with ApiServer(store, d2) as url:
            s2 = extract_attendance(conn, b2, d2, url)
        end_batch(ctl, b2)
        cur = ctl.cursor()
        windows = cur.execute("SELECT DISTINCT BatchID, SourceFile FROM raw.Attendance ORDER BY BatchID;").fetchall()

    assert s1.window[0].year == 1900 and s1.window[1] == s2.window[0]
    assert s2.window[1].date() == d2
    assert [w.SourceFile for w in windows] == [
        "/attendance?modified_since=1900-01-01T00:00:00.000&modified_until=2025-10-31T23:59:59.999",
        "/attendance?modified_since=2025-10-31T23:59:59.999&modified_until=2025-12-19T23:59:59.999"]

    # Together the two batches hold exactly the store's records modified by d2, nothing twice.
    with store.open() as f:
        want = sorted(r[0] for r in list(csv.reader(f))[1:] if r[5] <= "2025-12-19T23:59:59.999")
    with connect(settings) as c:
        got = sorted(r[0] for r in c.cursor().execute("SELECT AttendanceRecordID FROM raw.Attendance;").fetchall())
        wm = c.cursor().execute("SELECT WatermarkValue, PreviousValue, UpdatedBatchID FROM etl.Watermark;").fetchone()
    assert got == want
    assert (wm.WatermarkValue, wm.PreviousValue, wm.UpdatedBatchID) == (s2.window[1], s2.window[0], b2)


def test_extract_rerun_same_batch(small_world):
    """Extracting twice in one batch leaves one copy in raw."""
    settings = fresh_db("P4Rerun", small_world["landing"])
    with connect(settings, autocommit=True) as ctl, connect(settings) as conn:
        b = start_batch(ctl, "Full", LAST_DAY)
        counts = []
        for _ in range(2):
            for feed in FILE_FEEDS.values():
                extract_files(conn, feed, b, LAST_DAY, small_world["landing"])
            with ApiServer(small_world["store"], LAST_DAY) as url:
                s = extract_attendance(conn, b, LAST_DAY, url)
            cur = ctl.cursor()
            counts.append((
                tuple(cur.execute(f"SELECT COUNT(*) FROM raw.{f.entity}").fetchone()[0] for f in FILE_FEEDS.values()),
                cur.execute("SELECT COUNT(*) FROM raw.Attendance").fetchone()[0],
                cur.execute("SELECT COUNT(*) FROM dq.Quarantine").fetchone()[0],
                cur.execute("SELECT COUNT(*) FROM etl.FileManifest").fetchone()[0],
                s.window,
            ))
    assert counts[0] == counts[1]
    assert counts[0][1] > 0 and counts[0][2] > 0  # attendance loaded, malformed lines quarantined


def test_source_to_raw(loaded):
    """Source lines = raw rows + malformed lines, per feed, against the real year."""
    landing = loaded["root"] / "landing"
    with connect(loaded["settings"]) as c:
        cur = c.cursor()
        for feed in FILE_FEEDS.values():
            lines = sum(len(p.read_text().splitlines()) - 1 for p in landing.glob(f"{feed.prefix}*.csv"))
            raw = cur.execute(f"SELECT COUNT(*) FROM raw.{feed.entity}").fetchone()[0]
            bad = cur.execute("SELECT COUNT(*) FROM dq.Quarantine WHERE Entity = ? AND RawRowID IS NULL", feed.entity).fetchone()[0]
            assert lines == raw + bad, feed.source
        with loaded["store"].open() as f:
            records = sum(1 for _ in f) - 1
        assert cur.execute("SELECT COUNT(*) FROM raw.Attendance").fetchone()[0] == records
