"""Compare what the pipeline quarantined with the defect manifest, row by row (04-test-plan.md, Phase 5).

Each planted row is located the way the pipeline sees it:
- CSV files: file name + line number (raw.SourceFile, raw.SourceRowNumber; malformed lines by RecordKey).
- Attendance: the AttendanceRecordID at that line of the API's store. Duplicates share an ID, so
  attendance is compared as a multiset of (AttendanceRecordID, rule).

A row carrying several codes (DEC-24) is expected once, under the first rule it fails (03-etl.md § 5):
MALFORMED_ROW, MISSING_MANDATORY, INVALID_CODE, DUPLICATE (Reject). A row with none of those but an
ORPHAN_ID is expected as a LoadedAsUnknown / Resolved / Orphan copy. LATE_* codes aren't quarantined.
"""
from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

import pyodbc

CODE = {"students": "STU", "attendance": "ATT", "assessments": "ASM", "schools": "SCH", "teachers": "TCH", "courses": "CRS"}
ENTITY = {"students": "Student", "attendance": "Attendance", "assessments": "Assessment",
          "schools": "School", "teachers": "Teacher", "courses": "Course"}
REJECT_ORDER = ["MALFORMED_ROW", "MISSING_MANDATORY", "INVALID_CODE", "DUPLICATE"]
INVALID_RULE = {("students", "GradeLevel"): "STU_INVALID_GRADE", ("students", "Status"): "STU_INVALID_STATUS",
                ("students", "ExitDate"): "STU_EXIT_BEFORE_ENROLL", ("attendance", "Status"): "ATT_INVALID_STATUS",
                ("assessments", "Subject"): "ASM_INVALID_SUBJECT", ("assessments", "Score"): "ASM_SCORE_OUT_OF_RANGE"}
ORPHAN_RULE = {("students", "SchoolID"): "STU_UNKNOWN_SCHOOL", ("attendance", "StudentID"): "ATT_UNKNOWN_STUDENT",
               ("assessments", "StudentID"): "ASM_UNKNOWN_STUDENT", ("assessments", "CourseID"): "ASM_UNKNOWN_COURSE"}


def expected_rule(source: str, entries: list[dict]) -> str | None:
    codes = {e["defect_code"]: e for e in entries}
    for code in REJECT_ORDER:
        if code in codes:
            if code == "INVALID_CODE":
                return INVALID_RULE[(source, codes[code]["detail"]["field"])]
            return f"{CODE[source]}_{code}"
    if "ORPHAN_ID" in codes:
        return ORPHAN_RULE[(source, codes["ORPHAN_ID"]["detail"]["field"])]
    return None


def expected(manifest: dict, store: Path, as_of_drop: dict[str, bool] | None = None) -> tuple[Counter, Counter]:
    """Expected (file, line, rule) for CSV feeds and (AttendanceRecordID, rule) for attendance.
    `as_of_drop` limits CSV files to those visible in the load (file name -> visible)."""
    rows = defaultdict(list)
    for e in manifest["defects"]:
        rows[(e["source"], e["file_or_endpoint"], e["row"])].append(e)
    with store.open(newline="", encoding="utf-8") as f:
        att_ids = [r[0] for r in csv.reader(f)]  # index = line - 1
    files, att = Counter(), Counter()
    for (source, where, row), entries in rows.items():
        rule = expected_rule(source, entries)
        if rule is None:
            continue
        if source == "attendance":
            att[(att_ids[row - 1], rule)] += 1
        elif as_of_drop is None or as_of_drop.get(where, False):
            files[(where, row, rule)] += 1
    return files, att


def found(conn: pyodbc.Connection, dispositions: tuple[str, ...] = ("Rejected", "LoadedAsUnknown", "Resolved", "Orphan")) -> tuple[Counter, Counter]:
    """What the pipeline quarantined, across all batches, in the same shape as `expected`."""
    cur = conn.cursor()
    marks = ", ".join("?" * len(dispositions))
    files, att = Counter(), Counter()
    for source, entity in ENTITY.items():
        if source == "attendance":
            q = cur.execute(f"""SELECT r.AttendanceRecordID, q.RuleCode FROM dq.Quarantine q
                                JOIN raw.Attendance r ON r.RawRowID = q.RawRowID
                                WHERE q.Entity = 'Attendance' AND q.Disposition IN ({marks});""", *dispositions)
            for rec_id, rule in q.fetchall():
                att[(rec_id, rule)] += 1
            continue
        q = cur.execute(f"""SELECT r.SourceFile, r.SourceRowNumber, q.RuleCode FROM dq.Quarantine q
                            JOIN raw.{entity} r ON r.RawRowID = q.RawRowID
                            WHERE q.Entity = ? AND q.Disposition IN ({marks});""", entity, *dispositions)
        for f_, n, rule in q.fetchall():
            files[(f_, n, rule)] += 1
        q = cur.execute(f"""SELECT q.RecordKey, q.RuleCode FROM dq.Quarantine q
                            WHERE q.Entity = ? AND q.RawRowID IS NULL AND q.Disposition IN ({marks});""", entity, *dispositions)
        for key, rule in q.fetchall():
            name, line = key.rsplit(":", 1)
            files[(name, int(line), rule)] += 1
    return files, att


def compare(conn: pyodbc.Connection, manifest_path: Path, store: Path) -> dict:
    manifest = json.loads(manifest_path.read_text())
    exp_files, exp_att = expected(manifest, store)
    got_files, got_att = found(conn)
    return {
        "missing_files": exp_files - got_files, "extra_files": got_files - exp_files,
        "missing_attendance": exp_att - got_att, "extra_attendance": got_att - exp_att,
        "expected": sum(exp_files.values()) + sum(exp_att.values()),
        "found": sum(got_files.values()) + sum(got_att.values()),
    }
