"""Phase 2 tests for the synthetic source generator (04-test-plan.md § 2).

Three full generations run once per session: two with defects (for determinism) and one clean
(the same world with nothing planted), so the manifest can be checked against a real diff.
"""
import csv
import hashlib
import json
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

import pytest
import yaml

from generator.generate import (ATTENDANCE_ENDPOINT, ATTENDANCE_STORE, COLUMNS, DEFAULT_CONFIG,
                                GenerationError, generate)
from generator.school_calendar import CalendarError, build_calendar

CFG = yaml.safe_load(DEFAULT_CONFIG.read_text())
PREFIX_TO_FEED = {"students_": "students", "schools_": "schools", "teachers_": "teachers",
                  "courses_": "courses", "assessments_": "assessments", ATTENDANCE_STORE: "attendance"}


def _run(root: Path, clean: bool = False, config: Path = DEFAULT_CONFIG):
    result = generate(config, root / "landing", root / "api", root / "manifest.json", clean=clean)
    return root, result


@pytest.fixture(scope="session")
def dirty(tmp_path_factory):
    return _run(tmp_path_factory.mktemp("dirty"))


@pytest.fixture(scope="session")
def clean(tmp_path_factory):
    return _run(tmp_path_factory.mktemp("clean"), clean=True)


def _files(root: Path) -> dict[str, Path]:
    return {p.name: p for p in sorted((root / "landing").glob("*.csv")) + sorted((root / "api").glob("*.csv"))}


def _feed(name: str) -> str:
    return next(feed for prefix, feed in PREFIX_TO_FEED.items() if name.startswith(prefix))


def _lines(path: Path | None) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()[1:] if path else []


# ---------------------------------------------------------------- test_seed_determinism

def test_seed_determinism(dirty, tmp_path):
    root_a, res_a = dirty
    root_b, res_b = _run(tmp_path)
    files_a, files_b = _files(root_a), _files(root_b)
    assert list(files_a) == list(files_b)
    for name in files_a:
        assert hashlib.sha256(files_a[name].read_bytes()).digest() == \
               hashlib.sha256(files_b[name].read_bytes()).digest(), name
    # DEC-23: the manifest matches on everything except its run timestamp
    ma, mb = (json.loads((r / "manifest.json").read_text()) for r in (root_a, root_b))
    ma.pop("generated_at"), mb.pop("generated_at")
    assert ma == mb


# ---------------------------------------------------------------- test_calendar

def test_calendar():
    cal = build_calendar(CFG["calendar"])
    assert len(cal.days) == 180
    assert (cal.first_day, cal.last_day) == (date(2025, 8, 25), date(2026, 6, 1))
    assert cal.first_day.weekday() == 0 and cal.last_day.weekday() == 0
    holidays = set()
    for a, b in CFG["calendar"]["holidays"]:
        holidays.update(a + timedelta(n) for n in range((b - a).days + 1))
    assert all(d.weekday() < 5 and d not in holidays for d in cal.days)
    assert list(cal.days) == sorted(set(cal.days))
    for window in ("Fall", "Winter", "Spring"):
        assert cal.window_days(window)


def test_calendar_rejects_wrong_day_count():
    bad = dict(CFG["calendar"], school_days=179)
    with pytest.raises(CalendarError, match="180 school days"):
        build_calendar(bad)


# ---------------------------------------------------------------- test_attendance_cap

def test_attendance_cap(dirty):
    root, result = dirty
    rows = len(_lines(root / "api" / ATTENDANCE_STORE))
    assert rows == result.rows["attendance"]
    assert rows < CFG["attendance"]["max_rows"] == 1_000_000


def test_attendance_cap_enforced(tmp_path):
    cfg = yaml.safe_load(DEFAULT_CONFIG.read_text())
    cfg["students"].update(initial=50, new_midyear=25)
    cfg["attendance"]["max_rows"] = 1000
    config = tmp_path / "small.yaml"
    config.write_text(yaml.safe_dump(cfg))
    with pytest.raises(GenerationError, match="cap"):
        _run(tmp_path, config=config)
    assert not (tmp_path / "manifest.json").exists()


# ---------------------------------------------------------------- test_manifest_complete

def test_manifest_complete(dirty, clean):
    """Every row the defects changed or added is in the manifest, and nothing else is."""
    (droot, dres), (croot, cres) = dirty, clean
    dfiles, cfiles = _files(droot), _files(croot)
    manifest = dres.manifest
    assert cres.manifest["defects"] == []

    def manifest_file(e):
        return ATTENDANCE_STORE if e["file_or_endpoint"] == ATTENDANCE_ENDPOINT else e["file_or_endpoint"]

    in_manifest = {(manifest_file(e), e["row"]) for e in manifest["defects"]}
    keys = defaultdict(set)
    for e in manifest["defects"]:
        keys[e["source"]].add(next(iter(e["record_key"].values())))

    changed = set()           # (file, line) of dirty rows that aren't in the clean output
    for name in sorted(set(dfiles) | set(cfiles)):
        dl, cl = _lines(dfiles.get(name)), _lines(cfiles.get(name))
        remaining = Counter(cl)
        for line_no, line in enumerate(dl, start=2):
            if remaining[line] > 0:
                remaining[line] -= 1
            else:
                changed.add((name, line_no))
        # Clean rows that vanished from the dirty output must belong to a record in the manifest
        feed = _feed(name)
        id_col = 1 if feed == "attendance" else 0
        for line, n in remaining.items():
            if n:
                rec_id = next(csv.reader([line]))[id_col]
                assert rec_id in keys[feed], f"{name}: unexplained change to {line!r}"

    assert changed == in_manifest

    # Each defect is planted in every feed it's configured for (on base rows, not only via copies)
    planted = {(e["defect_code"], e["source"]) for e in manifest["defects"]}
    for code, spec in CFG["defects"].items():
        for feed in spec.get("feeds", []) if isinstance(spec, dict) else []:
            assert (code, feed) in planted, (code, feed)
    assert manifest["summary"]["LATE_ARRIVING_DIM"] == CFG["defects"]["LATE_ARRIVING_DIM"]["count"]


def test_late_records_match_manifest(dirty, clean):
    root, result = dirty
    m = result.manifest["defects"]

    # A late fact is a row modified on a later day than its attendance date. The date is taken from
    # the clean store by AttendanceRecordID, because a stacked defect can blank it in the dirty one.
    cols = COLUMNS["attendance"]
    d_i, m_i = cols.index("AttendanceDate"), cols.index("ModifiedAt")
    with (clean[0] / "api" / ATTENDANCE_STORE).open() as f:
        att_date = {row[0]: row[d_i] for row in list(csv.reader(f))[1:]}
    late_facts = {e["row"] for e in m if e["defect_code"] == "LATE_ARRIVING_FACT"}
    found = set()
    with (root / "api" / ATTENDANCE_STORE).open() as f:
        for line_no, row in enumerate(csv.reader(f), start=1):
            if line_no > 1 and row[m_i][:10] != att_date[row[0]]:
                found.add(line_no)
    assert found == late_facts

    late_dims = {e["record_key"]["StudentID"] for e in m if e["defect_code"] == "LATE_ARRIVING_DIM"}
    first_drop, enroll = {}, {}
    cols = COLUMNS["students"]
    for p in sorted((root / "landing").glob("students_*.csv")):
        with p.open() as f:
            for row in list(csv.reader(f))[1:]:
                if len(row) != len(cols) or not row[0] or not row[6]:
                    continue
                first_drop.setdefault(row[0], row[9])
                enroll.setdefault(row[0], row[6])
    assert {s for s in first_drop if first_drop[s] > enroll[s]} == late_dims


def test_scd2_changes_complete(clean):
    """Every attribute change between consecutive versions is in scd2_changes, and nothing else is."""
    root, result = clean
    expected = {(c["entity"], c["id"], c["attribute"], str(c["old"]), str(c["new"]), c["effective_date"])
                for c in result.manifest["scd2_changes"]}
    found = set()
    for entity, prefix, tracked in (("student", "students_", ["GradeLevel", "SchoolID", "Status", "ExitDate"]),
                                    ("school", "schools_", ["SchoolName", "SchoolLevel", "Region", "PrincipalName"])):
        last = {}
        for p in sorted((root / "landing").glob(f"{prefix}*.csv")):
            with p.open() as f:
                for row in csv.DictReader(f):
                    rid = row["StudentID" if entity == "student" else "SchoolID"]
                    if rid in last:
                        for a in tracked:
                            if row[a] != last[rid][a]:
                                found.add((entity, rid, a, last[rid][a], row[a], row["ExtractDate"]))
                    last[rid] = row
    assert found == expected
    counts = Counter((c["entity"], c["attribute"]) for c in result.manifest["scd2_changes"])
    n = CFG["students"]["initial"]
    assert counts[("student", "GradeLevel")] == round(CFG["scd2"]["SCD2_GRADE_CHANGE"]["rate"] * n)
    assert counts[("student", "SchoolID")] == round(CFG["scd2"]["SCD2_TRANSFER"]["rate"] * n)
    assert counts[("student", "Status")] == round(CFG["scd2"]["SCD2_WITHDRAWAL"]["rate"] * n)
    assert counts[("school", "PrincipalName")] == CFG["scd2"]["SCD2_NEW_PRINCIPAL"]["count"]
    assert counts[("school", "Region")] == CFG["scd2"]["SCD2_REGION_CHANGE"]["count"]
