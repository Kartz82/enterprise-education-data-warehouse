"""Phase 5: staging and data quality (04-test-plan.md § 2)."""
import csv
from collections import Counter
from datetime import date

import pytest

from ingestion.feeds import ATTENDANCE_COLUMNS, FILE_FEEDS
from it_helpers import LAST_DAY, fresh_db, run_batch
from utilities.db import connect
from validation.manifest_check import compare, expected

pytestmark = pytest.mark.integration

GOOD = {
    "schools": ["SCH01", "Good School", "Elementary", "North", "Pat Lee", "2025-08-25"],
    "teachers": ["T0001", "Ann", "Ray", "SCH01", "Math", "2025-08-25"],
    "courses": ["C0001", "Math Grade 03", "Math", "03", "SCH01", "T0001", "2025-08-25"],
    "students": ["S000001", "Ana", "Bell", "2016-03-01", "03", "SCH01", "2025-08-25", "", "Active", "2025-08-25"],
    "assessments": ["S000001", "C0001", "Math", "Fall", "2025-09-25", "80.00"],
}


def variant(feed, **changes):
    row = list(GOOD[feed])
    for col, value in changes.items():
        row[FILE_FEEDS[feed].columns.index(col)] = value
    return row


# feed -> [(rule or None, row)]; rows are written in this order, so each rule's line number is known.
FILES = {
    "schools": [(None, GOOD["schools"]),
                ("SCH_MISSING_MANDATORY", variant("schools", SchoolID="SCH02", SchoolName="")),
                ("SCH_TYPE_CAST", variant("schools", SchoolID="SCH03", ExtractDate="2025-02-30")),
                ("SCH_DUPLICATE", GOOD["schools"]),
                ("SCH_MALFORMED_ROW", GOOD["schools"][:5])],
    "teachers": [(None, GOOD["teachers"]),
                 ("TCH_MISSING_MANDATORY", variant("teachers", TeacherID="T0002", LastName="")),
                 ("TCH_TYPE_CAST", variant("teachers", TeacherID="T0003", ExtractDate="soon")),
                 ("TCH_DUPLICATE", GOOD["teachers"]),
                 ("TCH_MALFORMED_ROW", GOOD["teachers"] + ["extra"])],
    "courses": [(None, GOOD["courses"]),
                ("CRS_MISSING_MANDATORY", variant("courses", CourseID="C0002", Subject="")),
                ("CRS_TYPE_CAST", variant("courses", CourseID="C0003", GradeLevel="003")),
                ("CRS_DUPLICATE", GOOD["courses"]),
                ("CRS_MALFORMED_ROW", GOOD["courses"][:6])],
    "students": [(None, GOOD["students"]),
                 ("STU_MISSING_MANDATORY", variant("students", StudentID="S000010", GradeLevel="")),
                 ("STU_TYPE_CAST", variant("students", StudentID="S000011", BirthDate="2015-02-30")),
                 ("STU_INVALID_GRADE", variant("students", StudentID="S000012", GradeLevel="13")),
                 ("STU_INVALID_STATUS", variant("students", StudentID="S000013", Status="Gone")),
                 ("STU_EXIT_BEFORE_ENROLL", variant("students", StudentID="S000014", ExitDate="2025-08-01")),
                 ("STU_DUPLICATE", GOOD["students"]),
                 ("STU_UNKNOWN_SCHOOL", variant("students", StudentID="S000015", SchoolID="SCH99")),
                 ("STU_MALFORMED_ROW", GOOD["students"] + ["x"])],
    "assessments": [(None, GOOD["assessments"]),
                    ("ASM_MISSING_MANDATORY", variant("assessments", TestWindow="Winter", Score="")),
                    ("ASM_TYPE_CAST", variant("assessments", TestWindow="Spring", Score="abc")),
                    ("ASM_INVALID_SUBJECT", variant("assessments", CourseID="C0002", Subject="XYZ")),
                    ("ASM_SCORE_OUT_OF_RANGE", variant("assessments", CourseID="C0003", Score="120.00")),
                    ("ASM_DUPLICATE", GOOD["assessments"]),
                    ("ASM_UNKNOWN_STUDENT", variant("assessments", StudentID="S999998")),
                    ("ASM_UNKNOWN_COURSE", variant("assessments", CourseID="C9999")),
                    ("ASM_MALFORMED_ROW", GOOD["assessments"][:4])],
}
ATT_GOOD = ["A0000001", "S000001", "SCH01", "2025-08-25", "Present", "2025-08-25T08:00:00"]
ATTENDANCE = [(None, ATT_GOOD),
              ("ATT_MISSING_MANDATORY", ["A0000002", "S000001", "SCH01", "2025-08-26", "", "2025-08-26T08:00:00"]),
              ("ATT_TYPE_CAST", ["A0000003", "S000001", "SCH01", "2025-02-30", "Present", "2025-08-27T08:00:00"]),
              ("ATT_INVALID_STATUS", ["A0000004", "S000001", "SCH01", "2025-08-28", "Q", "2025-08-28T08:00:00"]),
              ("ATT_DUPLICATE", ATT_GOOD),
              ("ATT_UNKNOWN_STUDENT", ["A0000005", "S999999", "SCH01", "2025-08-29", "Present", "2025-08-29T08:00:00"]),
              ("ATT_LATE_ARRIVING", ["A0000006", "S000001", "SCH01", "2025-09-02", "Absent", "2025-09-08T08:00:00"])]
FILE_NAMES = {"schools": "schools_20250825.csv", "teachers": "teachers_20250825.csv", "courses": "courses_20250825.csv",
              "students": "students_20250825.csv", "assessments": "assessments_Fall_2025-26.csv"}


def test_each_rule(tmp_path):
    """One bad row per rule quarantines exactly that row, under that rule, and nothing else."""
    landing = tmp_path / "landing"
    landing.mkdir()
    want = Counter()
    for feed, rows in FILES.items():
        with (landing / FILE_NAMES[feed]).open("w", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(FILE_FEEDS[feed].columns)
            for line, (rule, row) in enumerate(rows, start=2):
                w.writerow(row)
                if rule:
                    want[(FILE_NAMES[feed], line, rule)] += 1
    store = tmp_path / "attendance.csv"
    with store.open("w", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(ATTENDANCE_COLUMNS)
        w.writerows(row for _, row in ATTENDANCE)
    want_att = Counter((row[0], rule) for rule, row in ATTENDANCE if rule and rule != "ATT_LATE_ARRIVING")

    settings = fresh_db("P5Rules", landing)
    batch = run_batch(settings, store, "full", LAST_DAY)  # the whole batch, reconciliation included, succeeds

    with connect(settings) as c:
        cur = c.cursor()
        got = Counter()
        for feed, name in FILE_NAMES.items():
            entity = FILE_FEEDS[feed].entity
            for f_, n, rule in cur.execute(f"SELECT r.SourceFile, r.SourceRowNumber, q.RuleCode FROM dq.Quarantine q "
                                           f"JOIN raw.{entity} r ON r.RawRowID = q.RawRowID WHERE q.Entity = ?", entity):
                got[(f_, n, rule)] += 1
            for key, rule in cur.execute("SELECT RecordKey, RuleCode FROM dq.Quarantine WHERE Entity = ? AND RawRowID IS NULL", entity):
                name_, line = key.rsplit(":", 1)
                got[(name_, int(line), rule)] += 1
        got_att = Counter(tuple(r) for r in cur.execute(
            "SELECT r.AttendanceRecordID, q.RuleCode FROM dq.Quarantine q JOIN raw.Attendance r ON r.RawRowID = q.RawRowID "
            "WHERE q.Entity = 'Attendance'"))
        late = cur.execute("SELECT RowsFailed FROM dq.RuleResult WHERE BatchID = ? AND RuleCode = 'ATT_LATE_ARRIVING'",
                           batch).fetchone()[0]
        rules = {r[0] for r in cur.execute("SELECT RuleCode FROM dq.[Rule] WHERE IsActive = 1")}
        dispositions = {r.RuleCode: r.Disposition for r in cur.execute("SELECT RuleCode, Disposition FROM dq.Quarantine")}

    assert got == want
    assert got_att == want_att
    assert late == 1
    exercised = {k[2] for k in want} | {k[1] for k in want_att} | {"ATT_LATE_ARRIVING"}
    assert exercised == rules  # every rule in dq.Rule has a fixture row
    unknown = {"STU_UNKNOWN_SCHOOL", "ATT_UNKNOWN_STUDENT", "ASM_UNKNOWN_STUDENT", "ASM_UNKNOWN_COURSE"}
    assert all(dispositions[r] in ("LoadedAsUnknown", "Orphan") for r in unknown)
    assert all(d == "Rejected" for r, d in dispositions.items() if r not in unknown)


def school_days_between(conn, after: date, upto: date) -> int:
    return conn.cursor().execute("SELECT COUNT(*) FROM dw.DimDate WHERE IsSchoolDay = 1 AND [Date] > ? AND [Date] <= ?",
                                 after, upto).fetchone()[0]


def test_defects_match_manifest(loaded):
    """The quarantined rows equal the manifest's, row by row, under the first rule each row fails (DEC-24)."""
    with connect(loaded["settings"]) as c:
        result = compare(c, loaded["root"] / "manifest.json", loaded["store"])
        assert result["expected"] == result["found"] > 0
        for k in ("missing_files", "extra_files", "missing_attendance", "extra_attendance"):
            assert not result[k], (k, list(result[k].items())[:5])

        # ORPHAN_ID: loaded with -1, and an orphan once 10 school days have passed (DEC-20)
        rows = c.cursor().execute("""SELECT RuleCode, RecordDate, Disposition FROM dq.Quarantine
                                     WHERE RuleCode LIKE '%[_]UNKNOWN[_]%'""").fetchall()
        assert rows
        for r in rows:
            late = school_days_between(c, r.RecordDate, LAST_DAY) >= 10
            assert r.Disposition == ("Orphan" if late else "LoadedAsUnknown"), tuple(r)


def test_raw_to_stg(loaded):
    """Raw rows = rows accepted + rows quarantined, per entity, counted independently of the procs."""
    with connect(loaded["settings"]) as c:
        cur = c.cursor()
        for feed in list(FILE_FEEDS.values()) + [type("A", (), {"entity": "Attendance"})]:
            e = feed.entity
            raw = cur.execute(f"SELECT COUNT(*) FROM raw.{e} WHERE BatchID = ?", loaded["batch"]).fetchone()[0]
            rejected = cur.execute("SELECT COUNT(*) FROM dq.Quarantine WHERE BatchID = ? AND Entity = ? "
                                   "AND RawRowID IS NOT NULL AND Disposition = 'Rejected'", loaded["batch"], e).fetchone()[0]
            accepted = cur.execute(f"SELECT COUNT(*) FROM raw.{e} r WHERE r.BatchID = ? AND NOT EXISTS ("
                                   "SELECT 1 FROM dq.Quarantine q WHERE q.RawRowID = r.RawRowID AND q.Entity = ? "
                                   "AND q.Disposition = 'Rejected')", loaded["batch"], e).fetchone()[0]
            recon = cur.execute("SELECT RawRows, StgRows, QuarantinedRows FROM etl.RowCountReconciliation "
                                "WHERE BatchID = ? AND Entity = ?", loaded["batch"], e).fetchone()
            assert raw == accepted + rejected, e
            assert (recon.RawRows, recon.StgRows, recon.QuarantinedRows) == (raw, accepted, rejected), e
