"""What each source looks like to the loaders: columns, rule prefix, file names and drop dates."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

import yaml

from utilities.config import REPO_ROOT


class FaultInjected(RuntimeError):
    """Raised on purpose by EDW_FAIL_AT_STEP, after partial writes and before commit (04-test-plan.md § 1)."""


def maybe_fail(step_name: str) -> None:
    if os.environ.get("EDW_FAIL_AT_STEP") == step_name:
        raise FaultInjected(f"Fault injected in {step_name} (EDW_FAIL_AT_STEP).")


@dataclass(frozen=True)
class FileFeed:
    source: str          # SourceName in etl.FileManifest
    entity: str          # raw.<entity>, and the Entity in dq
    code: str            # rule prefix: STU, SCH, ...
    prefix: str          # file name prefix
    columns: tuple[str, ...]
    step: str            # step name in etl.Step


FILE_FEEDS = {
    "schools": FileFeed("schools", "School", "SCH", "schools_",
                        ("SchoolID", "SchoolName", "SchoolLevel", "Region", "PrincipalName", "ExtractDate"),
                        "ExtractSchools"),
    "teachers": FileFeed("teachers", "Teacher", "TCH", "teachers_",
                         ("TeacherID", "FirstName", "LastName", "SchoolID", "Department", "ExtractDate"),
                         "ExtractTeachers"),
    "courses": FileFeed("courses", "Course", "CRS", "courses_",
                        ("CourseID", "CourseName", "Subject", "GradeLevel", "SchoolID", "TeacherID", "ExtractDate"),
                        "ExtractCourses"),
    "students": FileFeed("students", "Student", "STU", "students_",
                         ("StudentID", "FirstName", "LastName", "BirthDate", "GradeLevel", "SchoolID",
                          "EnrollDate", "ExitDate", "Status", "ExtractDate"),
                         "ExtractStudents"),
    "assessments": FileFeed("assessments", "Assessment", "ASM", "assessments_",
                            ("StudentID", "CourseID", "Subject", "TestWindow", "TestDate", "Score"),
                            "ExtractAssessments"),
}

ATTENDANCE_COLUMNS = ("AttendanceRecordID", "StudentID", "SchoolID", "AttendanceDate", "Status", "ModifiedAt")

_DATED = re.compile(r"^[a-z]+_(\d{8})\.csv$")
_WINDOW = re.compile(r"^assessments_([A-Za-z]+)_(\d{4}-\d{2})\.csv$")
GENERATOR_CONFIG = REPO_ROOT / "datasets" / "generator_config.yaml"


@lru_cache(maxsize=4)
def _test_windows(config_path: Path) -> dict[str, date]:
    cfg = yaml.safe_load(config_path.read_text())
    return {name: w[1] for name, w in cfg["calendar"]["test_windows"].items()}


def drop_date(file_name: str, config_path: Path = GENERATOR_CONFIG) -> date:
    """The day a file becomes visible (DEC-04): the date in its name, or its test window's last day."""
    m = _DATED.match(file_name)
    if m:
        s = m.group(1)
        return date(int(s[:4]), int(s[4:6]), int(s[6:]))
    m = _WINDOW.match(file_name)
    if m:
        windows = _test_windows(config_path)
        if m.group(1) in windows:
            return windows[m.group(1)]
    raise ValueError(f"Can't tell the drop date of {file_name!r}.")
