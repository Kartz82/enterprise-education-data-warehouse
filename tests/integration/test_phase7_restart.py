"""Phase 7: incremental, rerun, resume and late facts (04-test-plan.md § 2, Definition of done #2–#4)."""
import os
from collections import defaultdict
from datetime import date

import pyodbc
import pytest

from it_helpers import LAST_DAY, fresh_db, run_batch, runner_as_of, sql_check
from orchestration.run import BatchFailed, Runner
from utilities.db import connect
from validation.checksum import table_checksums

pytestmark = pytest.mark.integration
OCT_31 = date(2025, 10, 31)


def checksums(settings):
    with connect(settings) as c:
        return table_checksums(c)


@pytest.fixture(scope="module")
def incremental_db(loaded):
    """The real year as a full load as of 2025-10-31, then an incremental load as of the last school day."""
    settings = fresh_db("Incremental", loaded["root"] / "landing")
    b1 = run_batch(settings, loaded["store"], "full", OCT_31)
    b2 = run_batch(settings, loaded["store"], "incremental", LAST_DAY)
    return {"settings": settings, "batches": (b1, b2)}


def test_full_equals_incremental(loaded, incremental_db):
    full, inc = checksums(loaded["settings"]), checksums(incremental_db["settings"])
    assert full["FactAttendance"][1] > 800_000
    assert inc == full


def test_rerun_no_change(incremental_db):
    settings = incremental_db["settings"]
    before = checksums(settings)
    # A rerun reprocesses from raw and never calls the API (03-etl.md § 3): nothing listens at this URL.
    r = Runner(settings, api_url="http://127.0.0.1:9")
    for batch in reversed(incremental_db["batches"]):  # the latest batch, then the first one
        r.rerun(batch)
    assert checksums(settings) == before
    assert sql_check(settings, "reconciliation_failed.sql") == []
    with connect(settings) as c:
        status = c.cursor().execute("SELECT Status FROM etl.BatchRun ORDER BY BatchID").fetchall()
    assert [s[0] for s in status] == ["Succeeded", "Succeeded"]


@pytest.fixture(scope="module")
def small_clean(small_world):
    settings = fresh_db("SmallClean", small_world["landing"])
    run_batch(settings, small_world["store"], "full", LAST_DAY)
    return checksums(settings), _raw_counts(settings)


def _raw_counts(settings):
    with connect(settings) as c:
        return {t: c.cursor().execute(f"SELECT COUNT(*) FROM raw.{t}").fetchone()[0]
                for t in ("School", "Teacher", "Course", "Student", "Attendance", "Assessment")}


@pytest.mark.parametrize("step", ["ExtractAttendance", "stg.usp_LoadAttendance", "dw.usp_LoadFactAttendance"])
def test_resume_after_failure(small_world, small_clean, step, no_fault):
    settings = fresh_db("Resume" + step.split(".")[-1].replace("usp_", ""), small_world["landing"])
    with runner_as_of(settings, small_world["store"], LAST_DAY) as r:
        os.environ["EDW_FAIL_AT_STEP"] = step
        with pytest.raises(BatchFailed) as failed:
            r.full(LAST_DAY)
        assert failed.value.step == step
        os.environ.pop("EDW_FAIL_AT_STEP")
        batch = r.resume()

    with connect(settings) as c:
        cur = c.cursor()
        b = cur.execute("SELECT Status, ResumeCount FROM etl.BatchRun WHERE BatchID = ?", batch).fetchone()
        runs = cur.execute("SELECT StepName, StepOrder, Attempt, Status FROM etl.StepRun WHERE BatchID = ? "
                           "ORDER BY StepOrder, Attempt", batch).fetchall()
    assert (b.Status, b.ResumeCount) == ("Succeeded", 1)
    by_step = defaultdict(list)
    for s in runs:
        by_step[s.StepName].append((s.Attempt, s.Status))
    failed_order = next(s.StepOrder for s in runs if s.StepName == step)
    for s in runs:
        if s.StepOrder < failed_order:
            assert by_step[s.StepName] == [(1, "Succeeded"), (2, "Skipped")], s.StepName
        elif s.StepOrder > failed_order:
            assert by_step[s.StepName] == [(1, "Succeeded")], s.StepName
    assert by_step[step] == [(1, "Failed"), (2, "Succeeded")]

    clean_sums, clean_raw = small_clean
    assert checksums(settings) == clean_sums
    assert _raw_counts(settings) == clean_raw  # nothing doubled by the failed attempt


def test_failed_batch_blocks_new(small_world, no_fault):
    settings = fresh_db("Blocked", small_world["landing"])
    with runner_as_of(settings, small_world["store"], LAST_DAY) as r:
        os.environ["EDW_FAIL_AT_STEP"] = "stg.usp_LoadStudent"
        with pytest.raises(BatchFailed):
            r.full(OCT_31)
        os.environ.pop("EDW_FAIL_AT_STEP")
        with pytest.raises(pyodbc.Error, match="Resume it before starting a new batch"):
            r.incremental(LAST_DAY)
        r.resume()
        r.incremental(LAST_DAY)  # allowed once the failed batch is resumed
    with connect(settings) as c:
        rows = c.cursor().execute("SELECT BatchType, Status FROM etl.BatchRun ORDER BY BatchID").fetchall()
    assert [tuple(x) for x in rows] == [("Full", "Succeeded"), ("Incremental", "Succeeded")]


def test_late_fact(small_world):
    """A late attendance record lands in a later batch and fills its past date."""
    by_row = defaultdict(list)
    for e in small_world["manifest"]["defects"]:
        if e["source"] == "attendance":
            by_row[e["row"]].append(e)
    entry = next(es[0] for es in by_row.values()
                 if [x["defect_code"] for x in es] == ["LATE_ARRIVING_FACT"]
                 and es[0]["record_key"]["AttendanceDate"] <= OCT_31.isoformat() < es[0]["detail"]["ModifiedAt"][:10])
    sid, day = entry["record_key"]["StudentID"], entry["record_key"]["AttendanceDate"]
    key = int(day.replace("-", ""))

    settings = fresh_db("LateFact", small_world["landing"])
    b1 = run_batch(settings, small_world["store"], "full", OCT_31)
    with connect(settings) as c:
        assert c.cursor().execute("SELECT COUNT(*) FROM dw.FactAttendance WHERE DateKey = ? AND StudentID = ?",
                                  key, sid).fetchone()[0] == 0
    b2 = run_batch(settings, small_world["store"], "incremental", LAST_DAY)
    with connect(settings) as c:
        cur = c.cursor()
        f = cur.execute("SELECT InsertedBatchID, SourceModifiedAt, StudentKey FROM dw.FactAttendance "
                        "WHERE DateKey = ? AND StudentID = ?", key, sid).fetchone()
        flagged = cur.execute("SELECT RowsFailed FROM dq.RuleResult WHERE BatchID = ? AND RuleCode = 'ATT_LATE_ARRIVING'",
                              b2).fetchone()[0]
    assert f is not None and f.InsertedBatchID == b2 and f.StudentKey > 0
    assert f.SourceModifiedAt.isoformat()[:19] == entry["detail"]["ModifiedAt"]
    assert flagged > 0 and b1 < b2
