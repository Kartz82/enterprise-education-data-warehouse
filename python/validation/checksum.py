"""One SHA-256 per dw table (04-test-plan.md § 1).

    python -m validation.checksum --db EduDW --other EduDW_SSIS    compare two warehouses on this server

Each table is read ordered by its natural key. Surrogate key values and batch columns are left out;
each surrogate key is replaced by the natural IDs behind it (for SCD2 keys, the ID and the version's
ValidFrom), because two correct loads can number rows differently.
"""
from __future__ import annotations

import hashlib

import pyodbc

QUERIES = {
    "DimDate": """SELECT DateKey, [Date], SchoolYear, IsSchoolDay, IsHoliday, HolidayName, TestWindow
                  FROM dw.DimDate ORDER BY DateKey""",
    "DimSchool": """SELECT SchoolID, ValidFrom, ValidTo, IsCurrent, SchoolName, SchoolLevel, Region, PrincipalName
                    FROM dw.DimSchool ORDER BY SchoolID, ValidFrom""",
    "DimStudent": """SELECT StudentID, ValidFrom, ValidTo, IsCurrent, FirstName, LastName, BirthDate, GradeLevel,
                            SchoolID, Status, EnrollDate, ExitDate
                     FROM dw.DimStudent ORDER BY StudentID, ValidFrom""",
    "DimTeacher": """SELECT TeacherID, FirstName, LastName, SchoolID, Department FROM dw.DimTeacher ORDER BY TeacherID""",
    "DimCourse": """SELECT CourseID, CourseName, Subject, GradeLevel, SchoolID, TeacherID FROM dw.DimCourse ORDER BY CourseID""",
    "FactAttendance": """SELECT f.DateKey, f.StudentID, st.StudentID, st.ValidFrom, sc.SchoolID, sc.ValidFrom,
                                f.AttendanceStatus, f.IsPresent, f.IsAbsent, f.IsTardy, f.IsExcused, f.SourceModifiedAt
                         FROM dw.FactAttendance f
                         JOIN dw.DimStudent st ON st.StudentKey = f.StudentKey
                         JOIN dw.DimSchool sc ON sc.SchoolKey = f.SchoolKey
                         ORDER BY f.DateKey, f.StudentID""",
    "FactAssessment": """SELECT f.StudentID, f.CourseID, f.TestWindow, f.DateKey, st.StudentID, st.ValidFrom,
                                sc.SchoolID, sc.ValidFrom, c.CourseID, t.TeacherID, f.Subject, f.Score
                         FROM dw.FactAssessment f
                         JOIN dw.DimStudent st ON st.StudentKey = f.StudentKey
                         JOIN dw.DimSchool sc ON sc.SchoolKey = f.SchoolKey
                         JOIN dw.DimCourse c ON c.CourseKey = f.CourseKey
                         JOIN dw.DimTeacher t ON t.TeacherKey = f.TeacherKey
                         ORDER BY f.StudentID, f.CourseID, f.TestWindow""",
    "FactEnrollment": """SELECT f.StudentID, f.EventDateKey, f.EventType, st.StudentID, st.ValidFrom,
                                fs.SchoolID, fs.ValidFrom, ts.SchoolID, ts.ValidFrom, f.GradeLevel, f.ExitStatus
                         FROM dw.FactEnrollment f
                         JOIN dw.DimStudent st ON st.StudentKey = f.StudentKey
                         JOIN dw.DimSchool fs ON fs.SchoolKey = f.FromSchoolKey
                         JOIN dw.DimSchool ts ON ts.SchoolKey = f.ToSchoolKey
                         ORDER BY f.StudentID, f.EventDateKey, f.EventType""",
}


def table_checksums(conn: pyodbc.Connection) -> dict[str, tuple[str, int]]:
    """{table: (sha256 hex, row count)}"""
    out = {}
    cur = conn.cursor()
    for table, sql in QUERIES.items():
        h, n = hashlib.sha256(), 0
        cur.execute(sql)
        while True:
            rows = cur.fetchmany(20_000)
            if not rows:
                break
            for r in rows:
                h.update(("\x1f".join("" if v is None else str(v) for v in r) + "\x1e").encode())
                n += 1
        out[table] = (h.hexdigest(), n)
    return out


def main() -> int:
    import argparse
    import sys
    from dataclasses import replace

    from utilities.config import load_settings
    from utilities.db import connect

    parser = argparse.ArgumentParser(prog="validation.checksum")
    parser.add_argument("--db", required=True)
    parser.add_argument("--other", default=None)
    args = parser.parse_args()
    base = load_settings()
    sums = {}
    for name in filter(None, [args.db, args.other]):
        with connect(replace(base, db_name=name)) as c:
            sums[name] = table_checksums(c)
    for table in QUERIES:
        cells = [f"{sums[n][table][0][:16]}… {sums[n][table][1]:>9,} rows" for n in sums]
        same = "" if len(sums) == 1 else ("  same" if len({sums[n][table] for n in sums}) == 1 else "  DIFFERENT")
        print(f"{table:<16} " + "   ".join(cells) + same)
    return 0 if len(sums) == 1 or len({str(v) for v in sums.values()}) == 1 else 1


if __name__ == "__main__":
    raise SystemExit(main())
