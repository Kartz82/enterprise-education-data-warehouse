"""Generate the synthetic sources and the defect manifest.

    python -m generator.generate [--config PATH] [--landing DIR] [--api-dir DIR] [--manifest PATH] [--clean]

Writes the CSV drops to the landing folder, the attendance store the mock API serves (Phase 3)
to the API folder, and datasets/defect_manifest.json. --clean builds the same world with no
planted defects; tests compare the two runs (04-test-plan.md, test_manifest_complete).

Defect placement (01-sources.md § 3, DEC-24, DEC-25):
- Facts (attendance, assessments): defects change the row in place.
- Dimensions (students, schools, teachers, courses): MISSING_MANDATORY, INVALID_CODE and
  MALFORMED_ROW go on an extra corrupted copy of an existing row, placed right after it, so a
  rejected row never removes a real member. ORPHAN_ID changes a student row in place.
- DUPLICATE adds an exact copy right after the row it copies. A copy carries every defect of its
  original, so one row can hold several codes; its manifest entries share the same `row`.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import os
import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

from generator.school_calendar import SchoolCalendar, build_calendar
from generator.world import World, build_world

log = logging.getLogger("edw.generator")

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = REPO_ROOT / "datasets" / "generator_config.yaml"
DEFAULT_MANIFEST = REPO_ROOT / "datasets" / "defect_manifest.json"
DEFAULT_API_DIR = REPO_ROOT / "datasets" / "api"
ATTENDANCE_STORE = "attendance.csv"
ATTENDANCE_ENDPOINT = "/attendance"
FILE_PREFIXES = ("students_", "schools_", "teachers_", "courses_", "assessments_")

COLUMNS = {
    "schools": ["SchoolID", "SchoolName", "SchoolLevel", "Region", "PrincipalName", "ExtractDate"],
    "teachers": ["TeacherID", "FirstName", "LastName", "SchoolID", "Department", "ExtractDate"],
    "courses": ["CourseID", "CourseName", "Subject", "GradeLevel", "SchoolID", "TeacherID", "ExtractDate"],
    "students": ["StudentID", "FirstName", "LastName", "BirthDate", "GradeLevel", "SchoolID",
                 "EnrollDate", "ExitDate", "Status", "ExtractDate"],
    "attendance": ["AttendanceRecordID", "StudentID", "SchoolID", "AttendanceDate", "Status", "ModifiedAt"],
    "assessments": ["StudentID", "CourseID", "Subject", "TestWindow", "TestDate", "Score"],
}
KEYS = {
    "schools": ["SchoolID", "ExtractDate"],
    "teachers": ["TeacherID", "ExtractDate"],
    "courses": ["CourseID", "ExtractDate"],
    "students": ["StudentID", "ExtractDate"],
    "attendance": ["StudentID", "AttendanceDate"],
    "assessments": ["StudentID", "CourseID", "TestWindow"],
}
DIMENSIONS = {"schools", "teachers", "courses", "students"}
MANDATORY = {
    "schools": ["SchoolID", "SchoolName", "SchoolLevel"],
    "teachers": ["TeacherID", "LastName", "SchoolID"],
    "courses": ["CourseID", "Subject", "GradeLevel", "SchoolID"],
    "students": ["StudentID", "GradeLevel", "SchoolID", "Status", "EnrollDate"],
    "attendance": ["StudentID", "SchoolID", "AttendanceDate", "Status"],
    "assessments": ["StudentID", "CourseID", "TestWindow", "Score"],
}
FEED_ORDER = ["schools", "teachers", "courses", "students", "attendance", "assessments"]


class GenerationError(RuntimeError):
    """The configured generation can't be produced (for example, the attendance cap is exceeded)."""


class Row:
    __slots__ = ("values", "orig", "codes", "extras", "touched", "malformed")

    def __init__(self, values: list[str]):
        self.values = values
        self.orig: list[str] | None = None       # values before the first in-place change
        self.codes: list[tuple[str, dict]] | None = None
        self.extras: list[Row] | None = None     # copies written right after this row
        self.touched: set[str] | None = None     # fields already changed by a defect
        self.malformed: str | None = None        # "extra" or "missing" field


@dataclass
class Feed:
    name: str
    files: dict[str, list[Row]]                  # file name -> base rows, in write order
    all: list[Row] = field(default_factory=list)  # base rows, then every copy added
    n_base: int = 0

    def __post_init__(self) -> None:
        for rows in self.files.values():
            self.all.extend(rows)
        self.n_base = len(self.all)

    def col(self, name: str) -> int:
        return COLUMNS[self.name].index(name)


# ---------------------------------------------------------------- feeds from the world

def build_feeds(world: World, late_dims: dict[str, int]) -> dict[str, Feed]:
    days, last = world.cal.days, len(world.cal.days) - 1

    snap_dates = sorted({v[0] for s in world.schools for v in s.versions})
    schools: dict[str, list[Row]] = {}
    for d in snap_dates:
        rows = []
        for s in world.schools:
            region, principal = [(r, p) for eff, r, p in s.versions if eff <= d][-1]
            rows.append(Row([s.id, s.name, s.level, region, principal, d.isoformat()]))
        schools[f"schools_{d:%Y%m%d}.csv"] = rows

    first = days[0]
    teachers = {f"teachers_{first:%Y%m%d}.csv": [Row(r + [first.isoformat()]) for r in world.teachers]}
    courses = {f"courses_{first:%Y%m%d}.csv": [Row(r + [first.isoformat()]) for r in world.courses]}

    by_idx: dict[int, list[Row]] = {}
    for st in world.students:
        enroll = days[st.enroll_idx].isoformat()
        for vi, (start, a) in enumerate(st.versions):
            idx = min(st.enroll_idx + late_dims.get(st.id, 0), last) if vi == 0 else start
            exit_ = a["ExitDate"].isoformat() if a["ExitDate"] else ""
            row = Row([st.id, st.first, st.last, st.birth.isoformat(), a["GradeLevel"], a["SchoolID"],
                       enroll, exit_, a["Status"], days[idx].isoformat()])
            if vi == 0 and st.id in late_dims:
                row.codes = [("LATE_ARRIVING_DIM", {"EnrollDate": enroll, "FirstDrop": days[idx].isoformat()})]
            by_idx.setdefault(idx, []).append(row)
    students = {f"students_{days[i]:%Y%m%d}.csv": by_idx[i] for i in sorted(by_idx)}

    attendance = {ATTENDANCE_STORE: [Row(r) for r in world.attendance]}
    assessments = {f"assessments_{w}_{world.school_year}.csv": [Row(r) for r in rows]
                   for w, rows in world.assessments.items()}

    return {"schools": Feed("schools", schools), "teachers": Feed("teachers", teachers),
            "courses": Feed("courses", courses), "students": Feed("students", students),
            "attendance": Feed("attendance", attendance), "assessments": Feed("assessments", assessments)}


# ---------------------------------------------------------------- defects

def _count(spec: dict, feed: Feed, min_per_feed: int) -> int:
    return max(min_per_feed, round(spec["rate"] * feed.n_base))


def _pick(rng: random.Random, rows: list[Row], k: int, ok) -> list[Row]:
    chosen, seen = [], set()
    while len(chosen) < k:
        if len(seen) >= len(rows):
            raise GenerationError(f"Not enough eligible rows to plant {k} defects.")
        i = rng.randrange(len(rows))
        if i in seen:
            continue
        seen.add(i)
        if ok(rows[i]):
            chosen.append(rows[i])
    return chosen


def _tag(row: Row, code: str, detail: dict) -> None:
    if row.codes is None:
        row.codes = []
    row.codes.append((code, detail))


def _set(feed: Feed, row: Row, fld: str, value: str) -> None:
    if row.orig is None:
        row.orig = list(row.values)
    row.values[feed.col(fld)] = value
    if row.touched is None:
        row.touched = set()
    row.touched.add(fld)


def _copy(feed: Feed, row: Row) -> Row:
    new = Row(list(row.values))
    new.orig = list(row.orig) if row.orig else list(row.values)
    new.codes = list(row.codes) if row.codes else None
    new.touched = set(row.touched) if row.touched else None
    if row.extras is None:
        row.extras = []
    row.extras.append(new)
    feed.all.append(new)
    return new


def _free(row: Row, fld: str) -> bool:
    return not row.touched or fld not in row.touched


def plant_defects(feeds: dict[str, Feed], cfg: dict, cal: SchoolCalendar, rng: random.Random,
                  single_version: set[str]) -> None:
    dcfg = cfg["defects"]
    mn = dcfg["min_per_feed"]
    last_day = cal.last_day

    # 1. ORPHAN_ID, in place
    spec = dcfg["ORPHAN_ID"]
    for name in spec["feeds"]:
        feed = feeds[name]
        if name == "students":
            sid, sch = feed.col("StudentID"), feed.col("SchoolID")
            rows = _pick(rng, feed.all, _count(spec, feed, mn),
                         lambda r: r.values[sid] in single_version and not r.codes and _free(r, "SchoolID"))
            for r in rows:
                value = f"SCH{rng.randint(90, 99)}"
                _set(feed, r, "SchoolID", value)
                _tag(r, "ORPHAN_ID", {"field": "SchoolID", "value": value})
        else:
            fields = ["StudentID"] if name == "attendance" else ["StudentID", "CourseID"]
            for r in _pick(rng, feed.all, _count(spec, feed, mn),
                           lambda r: any(_free(r, f) for f in fields)):
                fld = rng.choice([f for f in fields if _free(r, f)])
                value = f"S9{rng.randrange(100000):05d}" if fld == "StudentID" else f"C9{rng.randrange(1000):03d}"
                _set(feed, r, fld, value)
                _tag(r, "ORPHAN_ID", {"field": fld, "value": value})

    # 2. LATE_ARRIVING_FACT, in place: ModifiedAt moves 3-20 days later, never past the last school day
    spec = dcfg["LATE_ARRIVING_FACT"]
    lo, hi = spec["delay_days"]
    feed = feeds["attendance"]
    dcol, mcol = feed.col("AttendanceDate"), feed.col("ModifiedAt")
    for r in _pick(rng, feed.all, _count(spec, feed, mn),
                   lambda r: (last_day - date.fromisoformat(r.values[dcol])).days >= lo and _free(r, "ModifiedAt")):
        d = date.fromisoformat(r.values[dcol])
        delay = rng.randint(lo, min(hi, (last_day - d).days))
        value = (datetime.fromisoformat(r.values[mcol]) + timedelta(days=delay)).isoformat()
        _set(feed, r, "ModifiedAt", value)
        _tag(r, "LATE_ARRIVING_FACT", {"ModifiedAt": value, "delay_days": delay})

    # 3. MISSING_MANDATORY: in place for facts, on a corrupted copy for dimensions
    spec = dcfg["MISSING_MANDATORY"]
    for name in spec["feeds"]:
        feed = feeds[name]
        base = feed.all[: feed.n_base]
        fields = MANDATORY[name]
        for r in _pick(rng, base, _count(spec, feed, mn), lambda r: any(_free(r, f) for f in fields)):
            target = _copy(feed, r) if name in DIMENSIONS else r
            fld = rng.choice([f for f in fields if _free(target, f)])
            _set(feed, target, fld, "")
            _tag(target, "MISSING_MANDATORY", {"field": fld})

    # 4. INVALID_CODE: same placement as MISSING_MANDATORY
    spec = dcfg["INVALID_CODE"]
    for name in spec["feeds"]:
        feed = feeds[name]
        base = feed.all[: feed.n_base]
        for r in _pick(rng, base, _count(spec, feed, mn), lambda r: _invalid_options(name, r)):
            target = _copy(feed, r) if name in DIMENSIONS else r
            fld, value = rng.choice(_invalid_options(name, target))
            if fld == "ExitDate":
                enroll = date.fromisoformat(target.values[feed.col("EnrollDate")])
                value = (enroll - timedelta(days=rng.randint(1, 30))).isoformat()
            _set(feed, target, fld, value)
            _tag(target, "INVALID_CODE", {"field": fld, "value": value})

    # 5. DUPLICATE: an exact copy, right after the row it copies
    spec = dcfg["DUPLICATE"]
    for name in spec["feeds"]:
        feed = feeds[name]
        for r in _pick(rng, list(feed.all), _count(spec, feed, mn), lambda r: True):
            _tag(_copy(feed, r), "DUPLICATE", {})

    # 6. MALFORMED_ROW: a field added or dropped. Copy for dimensions; in place for facts, but never
    #    on a row that has a duplicate after it (the duplicate would stop being one).
    spec = dcfg["MALFORMED_ROW"]
    for name in spec["feeds"]:
        feed = feeds[name]
        ok = (lambda r: r.malformed is None) if name in DIMENSIONS else (lambda r: r.malformed is None and not r.extras)
        for r in _pick(rng, list(feed.all), _count(spec, feed, mn), ok):
            target = _copy(feed, r) if name in DIMENSIONS else r
            target.malformed = rng.choice(["extra", "missing"])
            n = len(COLUMNS[name]) + (1 if target.malformed == "extra" else -1)
            _tag(target, "MALFORMED_ROW", {"fields": n})


def _invalid_options(feed: str, r: Row) -> list[tuple[str, str]]:
    options = {
        "students": [("GradeLevel", "13"), ("Status", "Inactive"), ("ExitDate", "")],
        "attendance": [("Status", "Q")],
        "assessments": [("Subject", "XYZ"), ("Score", "120.00")],
    }.get(feed, [])
    return [(f, v) for f, v in options if _free(r, f)]


# ---------------------------------------------------------------- output

def _lines(rows: list[Row]):
    for r in rows:
        yield r
        if r.extras:
            yield from _lines(r.extras)


def _render(feed: str, r: Row) -> list[str]:
    if r.malformed == "extra":
        return r.values + ["EXTRA"]
    if r.malformed == "missing":
        return r.values[:-1]
    return r.values


def write_feeds(feeds: dict[str, Feed], landing: Path, api_dir: Path) -> list[Path]:
    landing.mkdir(parents=True, exist_ok=True)
    api_dir.mkdir(parents=True, exist_ok=True)
    for p in landing.glob("*.csv"):
        if p.name.startswith(FILE_PREFIXES):
            p.unlink()
    written = []
    for name in FEED_ORDER:
        folder = api_dir if name == "attendance" else landing
        for fname, rows in feeds[name].files.items():
            path = folder / fname
            with path.open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f, lineterminator="\n")
                w.writerow(COLUMNS[name])
                for r in _lines(rows):
                    w.writerow(_render(name, r))
            written.append(path)
    return written


def manifest_entries(feeds: dict[str, Feed]) -> list[dict]:
    entries = []
    for name in FEED_ORDER:
        feed = feeds[name]
        key_idx = [(k, COLUMNS[name].index(k)) for k in KEYS[name]]
        for fname, rows in feed.files.items():
            where = ATTENDANCE_ENDPOINT if name == "attendance" else fname
            for line, r in enumerate(_lines(rows), start=2):  # line 1 is the header
                if not r.codes:
                    continue
                src = r.orig or r.values
                key = {k: src[i] for k, i in key_idx}
                for code, detail in r.codes:
                    e = {"defect_code": code, "source": name, "record_key": key,
                         "file_or_endpoint": where, "row": line}
                    if detail:
                        e["detail"] = detail
                    entries.append(e)
    return entries


# ---------------------------------------------------------------- entry points

@dataclass
class Result:
    files: list[Path]
    manifest: dict
    rows: dict[str, int]


def generate(config_path: Path = DEFAULT_CONFIG, landing: Path | None = None, api_dir: Path = DEFAULT_API_DIR,
             manifest_path: Path = DEFAULT_MANIFEST, clean: bool = False) -> Result:
    raw = config_path.read_bytes()
    cfg = yaml.safe_load(raw)
    landing = landing or _default_landing()
    cal = build_calendar(cfg["calendar"])

    world = build_world(cfg, cal)
    rng = random.Random(f"{cfg['seed']}:defects")

    late: dict[str, int] = {}
    if not clean:
        spec = cfg["defects"]["LATE_ARRIVING_DIM"]
        lo, hi = spec["lag_school_days"]
        for sid in sorted(rng.sample(world.new_student_ids, spec["count"])):
            late[sid] = rng.randint(lo, hi)

    feeds = build_feeds(world, late)
    if not clean:
        single = {st.id for st in world.students if len(st.versions) == 1 and st.id not in late}
        plant_defects(feeds, cfg, cal, rng, single)

    rows = {n: sum(1 for rs in f.files.values() for _ in _lines(rs)) for n, f in feeds.items()}
    cap = cfg["attendance"]["max_rows"]
    if rows["attendance"] > cap:
        raise GenerationError(f"Attendance feed would have {rows['attendance']:,} rows; the cap is {cap:,} (A-06).")

    files = write_feeds(feeds, landing, api_dir)
    entries = manifest_entries(feeds)
    summary: dict[str, int] = {}
    for e in entries:
        summary[e["defect_code"]] = summary.get(e["defect_code"], 0) + 1
    manifest = {
        "seed": cfg["seed"],
        "config_hash": hashlib.sha256(raw).hexdigest(),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "defects": entries,
        "scd2_changes": world.scd2_changes,
        "summary": dict(sorted(summary.items())),
    }
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    return Result(files, manifest, rows)


def _default_landing() -> Path:
    p = Path(os.environ.get("EDW_LANDING_DIR", "./datasets/landing"))
    return p if p.is_absolute() else REPO_ROOT / p


def main() -> None:
    from utilities.logging_setup import setup_logging

    parser = argparse.ArgumentParser(description="Generate EDW synthetic sources and the defect manifest.")
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--landing", type=Path, default=None, help="default: EDW_LANDING_DIR or datasets/landing")
    parser.add_argument("--api-dir", type=Path, default=DEFAULT_API_DIR)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--clean", action="store_true", help="same world, no planted defects")
    args = parser.parse_args()
    setup_logging()
    from dotenv import load_dotenv
    load_dotenv(REPO_ROOT / ".env", override=False)
    result = generate(args.config, args.landing, args.api_dir, args.manifest, args.clean)
    log.info("Wrote %d files", len(result.files))
    for name, n in result.rows.items():
        log.info("  %-11s %9s rows", name, f"{n:,}")
    log.info("Manifest: %d defect entries, %d SCD2 changes", len(result.manifest["defects"]),
             len(result.manifest["scd2_changes"]))
    for code, n in result.manifest["summary"].items():
        log.info("  %-19s %6s", code, f"{n:,}")


if __name__ == "__main__":
    main()
