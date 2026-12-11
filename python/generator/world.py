"""The clean synthetic world: schools, teachers, courses, students with their mid-year changes,
attendance and assessments. Everything here comes from one seeded RNG and one seeded Faker,
so the same config always builds the same world. Defects are planted later (defects.py)."""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from faker import Faker

from generator.school_calendar import SchoolCalendar

GRADES = ["KG"] + [f"{i:02d}" for i in range(1, 13)]


def grade_num(grade: str) -> int:
    return 0 if grade == "KG" else int(grade)


@dataclass
class School:
    id: str
    name: str
    level: str
    grades: list[str]
    # (effective date, Region, PrincipalName), oldest first
    versions: list[tuple[date, str, str]] = field(default_factory=list)


@dataclass
class Student:
    id: str
    first: str
    last: str
    birth: date
    enroll_idx: int                      # index into calendar.days
    ability: float
    # (from day index, attrs) oldest first; attrs: GradeLevel, SchoolID, Status, ExitDate
    versions: list[tuple[int, dict]] = field(default_factory=list)

    def state_on(self, idx: int) -> dict:
        current = self.versions[0][1]
        for start, attrs in self.versions:
            if start <= idx:
                current = attrs
        return current

    def exit_idx(self) -> int | None:
        """First day index the student is no longer enrolled, if they withdraw."""
        for start, attrs in self.versions:
            if attrs["Status"] == "Withdrawn":
                return start
        return None


@dataclass
class World:
    cal: SchoolCalendar
    schools: list[School]
    teachers: list[list[str]]            # rows in teachers feed order (without ExtractDate)
    courses: list[list[str]]             # rows in courses feed order (without ExtractDate)
    students: list[Student]
    new_student_ids: list[str]           # mid-year enrollees, in ID order
    attendance: list[list[str]]          # AttendanceRecordID, StudentID, SchoolID, AttendanceDate, Status, ModifiedAt
    assessments: dict[str, list[list[str]]]   # window -> rows
    scd2_changes: list[dict]
    school_year: str


def build_world(cfg: dict, cal: SchoolCalendar) -> World:
    rng = random.Random(f"{cfg['seed']}:world")
    fake = Faker("en_US")
    fake.seed_instance(cfg["seed"])
    days = cal.days
    lo, hi = cfg["students"]["change_window_days"]
    scd2_changes: list[dict] = []

    # Schools
    schools: list[School] = []
    used_names: set[str] = set()
    regions = list(cfg["schools"]["regions"])
    n = 0
    for level, spec in cfg["schools"]["levels"].items():
        for _ in range(spec["count"]):
            n += 1
            while True:
                name = f"{fake.last_name()} {level} School"
                if name not in used_names:
                    used_names.add(name)
                    break
            school = School(f"SCH{n:02d}", name, level, list(spec["grades"]))
            school.versions.append((days[0], regions[(n - 1) % len(regions)], fake.name()))
            schools.append(school)

    picks = rng.sample(schools, cfg["scd2"]["SCD2_NEW_PRINCIPAL"]["count"] + cfg["scd2"]["SCD2_REGION_CHANGE"]["count"])
    n_principal = cfg["scd2"]["SCD2_NEW_PRINCIPAL"]["count"]
    for i, school in enumerate(picks):
        eff = days[rng.randint(lo, hi)]
        region, principal = school.versions[-1][1], school.versions[-1][2]
        if i < n_principal:
            new = fake.name()
            school.versions.append((eff, region, new))
            scd2_changes.append(_change("school", school.id, "PrincipalName", principal, new, eff))
        else:
            new = rng.choice([r for r in regions if r != region])
            school.versions.append((eff, new, principal))
            scd2_changes.append(_change("school", school.id, "Region", region, new, eff))

    # Teachers and courses
    teachers: list[list[str]] = []
    by_dept: dict[tuple[str, str], list[str]] = {}
    t = 0
    for school in schools:
        for dept, count in cfg["teachers"]["departments"].items():
            for _ in range(count):
                t += 1
                tid = f"T{t:04d}"
                teachers.append([tid, fake.first_name(), fake.last_name(), school.id, dept])
                by_dept.setdefault((school.id, dept), []).append(tid)

    courses: list[list[str]] = []
    course_index: dict[tuple[str, str, str], str] = {}
    c = 0
    for school in schools:
        rr: dict[str, int] = {}
        for grade in school.grades:
            for subject in cfg["courses"]["subjects"]:
                c += 1
                cid = f"C{c:04d}"
                pool = by_dept[(school.id, subject)]
                teacher = pool[rr.get(subject, 0) % len(pool)]
                rr[subject] = rr.get(subject, 0) + 1
                label = "Kindergarten" if grade == "KG" else f"Grade {grade}"
                courses.append([cid, f"{subject} {label}", subject, grade, school.id, teacher])
                course_index[(school.id, grade, subject)] = cid

    # Students
    schools_by_grade = {g: [s for s in schools if g in s.grades] for g in GRADES}
    same_level = {s.id: [o.id for o in schools if o.level == s.level and o.id != s.id] for s in schools}
    school_by_id = {s.id: s for s in schools}
    students: list[Student] = []

    def new_student(enroll_idx: int) -> Student:
        grade = rng.choice(GRADES)
        school = rng.choice(schools_by_grade[grade])
        age_years = grade_num(grade) + 6
        birth = date(cal.first_day.year - age_years, 9, 2) + timedelta(days=rng.randrange(365))
        st = Student(f"S{len(students) + 1:06d}", fake.first_name(), fake.last_name(), birth,
                     enroll_idx, rng.gauss(0, 8))
        st.versions.append((enroll_idx, {"GradeLevel": grade, "SchoolID": school.id,
                                         "Status": "Active", "ExitDate": None}))
        students.append(st)
        return st

    for _ in range(cfg["students"]["initial"]):
        new_student(0)

    # Mid-year changes, at most one per student, among the students enrolled on the first day
    sc = cfg["scd2"]
    n_init = cfg["students"]["initial"]
    k_grade = round(sc["SCD2_GRADE_CHANGE"]["rate"] * n_init)
    k_transfer = round(sc["SCD2_TRANSFER"]["rate"] * n_init)
    k_withdraw = round(sc["SCD2_WITHDRAWAL"]["rate"] * n_init)
    chosen = rng.sample(students, k_grade + k_transfer + k_withdraw)
    for i, st in enumerate(chosen):
        idx = rng.randint(lo, hi)
        eff = days[idx]
        old = st.versions[-1][1]
        new = dict(old)
        if i < k_grade:
            grades = school_by_id[old["SchoolID"]].grades
            pos = grades.index(old["GradeLevel"])
            new["GradeLevel"] = grades[pos + 1] if pos + 1 < len(grades) else grades[pos - 1]
            scd2_changes.append(_change("student", st.id, "GradeLevel", old["GradeLevel"], new["GradeLevel"], eff))
        elif i < k_grade + k_transfer:
            new["SchoolID"] = rng.choice(same_level[old["SchoolID"]])
            scd2_changes.append(_change("student", st.id, "SchoolID", old["SchoolID"], new["SchoolID"], eff))
        else:
            new["Status"], new["ExitDate"] = "Withdrawn", eff
            scd2_changes.append(_change("student", st.id, "Status", "Active", "Withdrawn", eff))
            scd2_changes.append(_change("student", st.id, "ExitDate", "", eff.isoformat(), eff))
        st.versions.append((idx, new))

    new_ids = [new_student(rng.randint(lo, hi)).id for _ in range(cfg["students"]["new_midyear"])]

    # Attendance: one row per enrolled student per school day
    att_cfg = cfg["attendance"]
    statuses = list(att_cfg["status_weights"])
    cum, total = [], 0.0
    for s in statuses:
        total += att_cfg["status_weights"][s]
        cum.append(total)
    h0, h1 = att_cfg["modified_hours"]
    span = (h1 - h0) * 3600

    spans = []  # per student: enroll idx, exit idx (exclusive), [(from idx, SchoolID)]
    for st in students:
        ex = st.exit_idx()
        spans.append((st.enroll_idx, ex if ex is not None else len(days),
                      [(start, a["SchoolID"]) for start, a in st.versions], st.id))
    attendance: list[list[str]] = []
    rec = 0
    for di, d in enumerate(days):
        dstr = d.isoformat()
        base = datetime(d.year, d.month, d.day, h0)
        for enroll, exit_, sch, sid in spans:
            if not (enroll <= di < exit_):
                continue
            school = sch[0][1]
            for start, s_id in sch:
                if start <= di:
                    school = s_id
            r = rng.random() * total
            status = statuses[-1]
            for s, edge in zip(statuses, cum):
                if r < edge:
                    status = s
                    break
            rec += 1
            modified = (base + timedelta(seconds=rng.randrange(span))).isoformat()
            attendance.append([f"A{rec:07d}", sid, school, dstr, status, modified])

    # Assessments: one file per window
    acfg = cfg["assessments"]
    assessments: dict[str, list[list[str]]] = {}
    for widx, window in enumerate(cal.test_windows):
        wdays = cal.window_days(window)
        rows = []
        for st, (enroll, exit_, _, _) in zip(students, spans):
            test_date = rng.choice(wdays)
            ti = days.index(test_date)
            if not (enroll <= ti < exit_):
                continue
            state = st.state_on(ti)
            for subject in cfg["courses"]["subjects"]:
                if state["GradeLevel"] not in acfg["tested_grades"][subject]:
                    continue
                score = rng.gauss(acfg["score_mean"] + st.ability + 2 * widx, acfg["score_sd"])
                score = min(100.0, max(0.0, score))
                cid = course_index[(state["SchoolID"], state["GradeLevel"], subject)]
                rows.append([st.id, cid, subject, window, test_date.isoformat(), f"{score:.2f}"])
        assessments[window] = rows

    scd2_changes.sort(key=lambda c: (c["effective_date"], c["entity"], c["id"], c["attribute"]))
    return World(cal, schools, teachers, courses, students, new_ids, attendance, assessments, scd2_changes,
                 cfg["school_year"])


def _change(entity: str, id_: str, attr: str, old, new, eff: date) -> dict:
    return {"entity": entity, "id": id_, "attribute": attr, "old": old, "new": new,
            "effective_date": eff.isoformat()}
