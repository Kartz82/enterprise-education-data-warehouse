# Phase 6 report: warehouse, SCD2, late keys, reconciliation

Run 2026-12-12 in the cloud build workspace (DEC-21). Only real output is quoted below.

## What was built

| Path | Role |
|---|---|
| `sql/warehouse/01_dimensions.sql`, `02_facts.sql`, `03_unknown_members.sql` | Star schema with enforced foreign keys, filtered indexes, `-1` members |
| `python/utilities/dimdate.py` | Fills `dw.DimDate` (365 days) from the generator's calendar during deploy |
| `sql/staging/02_views.sql` | `stg.vSchoolVersion`, `stg.vStudentVersion`: the SCD2 version chain, shared by loads and reconciliation |
| `dw.usp_LoadDimSchool`, `…DimStudent` | SCD2: close changed versions, insert new ones, set-based |
| `dw.usp_LoadDimTeacher`, `…DimCourse` | Type 1 MERGE on `RowHash` |
| `dw.usp_LoadFactEnrollment`, `…FactAttendance`, `…FactAssessment` | Facts MERGEd on their grain, keys looked up by date |
| `dw.usp_ResolveLateArrivingKeys` | Re-keys `-1` facts, resolves quarantine copies, declares orphans (DEC-20, DEC-29) |
| `etl.usp_Reconcile` | Three equations per entity; a failure fails the batch (DEC-17, DEC-30) |
| `tests/sql/*.sql` | Assertion scripts: zero rows means pass |

## On the real year (`make rebuild`, batch 1)

```
dw.usp_LoadDimSchool           in=40      out=13
dw.usp_LoadDimStudent          in=5300    out=5300
dw.usp_LoadFactEnrollment      in=5250    out=5250
dw.usp_LoadFactAttendance      in=899096  out=899096
dw.usp_LoadFactAssessment      in=26271   out=26271
dw.usp_ResolveLateArrivingKeys in=1850    out=0       rejected=1777   (new orphans)
Reconciliation: Assessment Pass, Attendance Pass, Course Pass, School Pass, Student Pass, Teacher Pass
```

Enrollment events: Enroll 5,100 · Transfer 100 · Withdraw 50, exactly the planted withdrawals and transfers.
School versions 13 = 10 schools + 3 planted changes. Student versions 5,300 = 5,100 students + 200 planted changes.

| Entity | Source | Malformed | Raw | Accepted | Quarantined | Duplicates | Dw | Expected dw |
|---|---|---|---|---|---|---|---|---|
| Assessment | 26,587 | 26 | 26,561 | 26,271 | 290 | 131 | 26,271 | 26,271 |
| Attendance | 909,042 | 0 | 909,042 | 899,096 | 9,946 | 4,502 | 899,096 | 899,096 |
| Course | 151 | 0 | 151 | 150 | 1 | 0 | 150 | 150 |
| School | 41 | 0 | 41 | 40 | 1 | 0 | 13 | 13 |
| Student | 5,363 | 5 | 5,358 | 5,300 | 58 | 25 | 5,300 | 5,300 |
| Teacher | 251 | 0 | 251 | 250 | 1 | 0 | 250 | 250 |

## Tests

| Test | Result |
|---|---|
| `test_scd2_history` | PASSED: all 253 manifest changes have a version starting on the effective date with the new value, and the previous version ends that day with the old value; one current version per ID; no overlaps or gaps |
| `test_unknown_members` | PASSED |
| `test_fact_grain_unique` | PASSED |
| `test_late_dimension` | PASSED: a full load the school day before a late student's first drop gives their facts `-1` and quarantine copies; the next incremental batch re-keys every fact to the version valid on its date and marks the copies `Resolved` |
| `test_reconciliation` | PASSED: six `Pass` rows, none failed |

**Checking a test:** with the student's first version starting on its drop date instead of `EnrollDate` (no DEC-28), `test_late_dimension` failed (`1 failed`); restored, it passes.

## What to defend in an interview

1. **SCD2 from the full chain, set-based.** Versions come from every row stg kept, so a batch spanning several changes gets each one; consecutive identical versions collapse.
2. **Reconciliation compares content.** A rerun writes nothing, yet must pass; comparing what dw holds with what stg says it should hold proves both a first load and a rerun.
3. **Late dimensions are fixed, not hidden.** A fact never waits and never drops: it loads with `-1`, is re-keyed when the member arrives, and is reported as an orphan if it never does.
