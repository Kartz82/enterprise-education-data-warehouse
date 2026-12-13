"""Phase 6: warehouse, SCD2, late-arriving keys, reconciliation (04-test-plan.md § 2)."""
from datetime import date

import pytest
import yaml

from generator.generate import DEFAULT_CONFIG
from generator.school_calendar import build_calendar
from it_helpers import fresh_db, run_batch, sql_check
from utilities.db import connect

pytestmark = pytest.mark.integration
CAL = build_calendar(yaml.safe_load(DEFAULT_CONFIG.read_text())["calendar"])


def _s(v) -> str:
    return "" if v is None else (v.isoformat() if isinstance(v, date) else str(v))


def test_scd2_history(loaded):
    """Each manifest scd2_changes entry has a version starting on its effective date with the new value, the
    previous version ends on that date with the old value; one current version per ID; no overlaps or gaps."""
    changes = loaded["manifest"]["scd2_changes"]
    assert len(changes) == 253
    with connect(loaded["settings"]) as c:
        cur = c.cursor()
        for ch in changes:
            table, key = ("dw.DimStudent", "StudentID") if ch["entity"] == "student" else ("dw.DimSchool", "SchoolID")
            attr = ch["attribute"]
            rows = cur.execute(f"SELECT ValidFrom, ValidTo, {attr} AS v FROM {table} WHERE {key} = ? ORDER BY ValidFrom",
                               ch["id"]).fetchall()
            eff = date.fromisoformat(ch["effective_date"])
            new = [r for r in rows if r.ValidFrom == eff]
            prev = [r for r in rows if r.ValidTo == eff]
            assert len(new) == 1 and _s(new[0].v) == str(ch["new"]), ch
            assert len(prev) == 1 and _s(prev[0].v) == str(ch["old"]), ch
    assert sql_check(loaded["settings"], "scd2_one_current_version.sql") == []
    assert sql_check(loaded["settings"], "scd2_no_overlap.sql") == []


def test_unknown_members(loaded):
    assert sql_check(loaded["settings"], "unknown_members.sql") == []


def test_fact_grain_unique(loaded):
    assert sql_check(loaded["settings"], "fact_grain_unique.sql") == []
    with connect(loaded["settings"]) as c:
        n = c.cursor().execute("SELECT (SELECT COUNT(*) FROM dw.FactAttendance), (SELECT COUNT(*) FROM stg.Attendance)").fetchone()
    assert n[0] == n[1] > 0


def test_late_dimension(small_world):
    """A late-arriving student's facts load with -1, then carry the right StudentKey once the student
    arrives, and their quarantine copies become Resolved (DEC-20)."""
    late = [e for e in small_world["manifest"]["defects"] if e["defect_code"] == "LATE_ARRIVING_DIM"]
    entry = next(e for e in late if e["detail"]["EnrollDate"] < e["detail"]["FirstDrop"])
    sid = entry["record_key"]["StudentID"]
    enroll, first_drop = (date.fromisoformat(entry["detail"][k]) for k in ("EnrollDate", "FirstDrop"))
    d1 = max(d for d in CAL.days if d < first_drop)
    assert d1 >= enroll

    settings = fresh_db("P6LateDim", small_world["landing"])
    b1 = run_batch(settings, small_world["store"], "full", d1)
    with connect(settings) as c:
        cur = c.cursor()
        keys = {r[0] for r in cur.execute("SELECT StudentKey FROM dw.FactAttendance WHERE StudentID = ?", sid)}
        copies = cur.execute("SELECT Disposition FROM dq.Quarantine WHERE RuleCode = 'ATT_UNKNOWN_STUDENT' "
                             "AND RecordKey LIKE ? + '|%'", sid).fetchall()
        n_facts = cur.execute("SELECT COUNT(*) FROM dw.FactAttendance WHERE StudentID = ?", sid).fetchone()[0]
    assert keys == {-1} and n_facts > 0
    assert len(copies) == n_facts and {r[0] for r in copies} <= {"LoadedAsUnknown", "Orphan"}

    b2 = run_batch(settings, small_world["store"], "incremental", first_drop)
    with connect(settings) as c:
        cur = c.cursor()
        wrong = cur.execute("""SELECT COUNT(*) FROM dw.FactAttendance f JOIN dw.DimDate dd ON dd.DateKey = f.DateKey
                               WHERE f.StudentID = ? AND f.StudentKey <> (SELECT StudentKey FROM dw.DimStudent d
                                     WHERE d.StudentID = f.StudentID AND d.ValidFrom <= dd.[Date] AND dd.[Date] < d.ValidTo)""",
                            sid).fetchone()[0]
        first_from = cur.execute("SELECT MIN(ValidFrom) FROM dw.DimStudent WHERE StudentID = ?", sid).fetchone()[0]
        copies = cur.execute("SELECT Disposition, ResolvedBatchID FROM dq.Quarantine WHERE RuleCode = 'ATT_UNKNOWN_STUDENT' "
                             "AND RecordKey LIKE ? + '|%' AND BatchID = ?", sid, b1).fetchall()
    assert wrong == 0
    assert first_from == enroll  # the first version starts on EnrollDate, not on the later drop (DEC-28)
    assert copies and all(tuple(r) == ("Resolved", b2) for r in copies)


def test_reconciliation(loaded):
    assert sql_check(loaded["settings"], "reconciliation_failed.sql") == []
    with connect(loaded["settings"]) as c:
        rows = c.cursor().execute("SELECT Entity, Status FROM etl.RowCountReconciliation WHERE BatchID = ?",
                                  loaded["batch"]).fetchall()
    assert sorted(tuple(r) for r in rows) == sorted((e, "Pass") for e in
                                                    ["School", "Teacher", "Course", "Student", "Attendance", "Assessment"])
