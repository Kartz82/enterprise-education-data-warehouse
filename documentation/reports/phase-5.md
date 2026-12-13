# Phase 5 report: staging and data quality

Run 2026-12-12 in the cloud build workspace (DEC-21). Only real output is quoted below.

## What was built

| Path | Role |
|---|---|
| `sql/staging/01_tables.sql` | `stg.School`, `Teacher`, `Course`, `Student`, `Attendance`, `Assessment` (typed) |
| `sql/procedures/stg.usp_Load*` | Six procs: rules set-based in precedence order, quarantine with the row as JSON, `dq.RuleResult` per rule, then MERGE on the natural key |
| `python/validation/manifest_check.py` | Compares the quarantine with the defect manifest, row by row |

Rules (`dq.Rule`, 34): `MALFORMED_ROW` (5 file feeds, in the loader), `MISSING_MANDATORY` and `TYPE_CAST` (6 each), six validity rules, `DUPLICATE` (6), four referential rules (UnknownMember) and `ATT_LATE_ARRIVING` (Flag).

## On the real year (`make rebuild`, batch 1)

```
stg.usp_LoadSchool       in=41      out=40      rejected=1
stg.usp_LoadTeacher      in=251     out=250     rejected=1
stg.usp_LoadCourse       in=151     out=150     rejected=1
stg.usp_LoadStudent      in=5358    out=5300    rejected=58
stg.usp_LoadAttendance   in=909042  out=899096  rejected=9946
stg.usp_LoadAssessment   in=26561   out=26271   rejected=290
Defect manifest: 12189 planted rows expected in quarantine, 12189 found, 0 mismatches
```

Quarantine by disposition: Rejected 10,328 · Orphan 1,777 · LoadedAsUnknown 84 (still inside the 10-school-day grace period).
`ATT_LATE_ARRIVING` flagged 8,991 rows. That is exactly the manifest's late rows (9,081) minus the 90 rejected for another defect first.

## Tests

| Test | Result |
|---|---|
| `test_each_rule` | PASSED: a fixture with one bad row per rule, across five files and the API, run as a real batch. Every one of the 34 rules quarantines exactly its row, under its own rule; the good rows load; the batch reconciles |
| `test_defects_match_manifest` | PASSED: quarantine = manifest, row by row, with stacked defects judged by the first rule they fail (DEC-24); every unknown-member copy is an Orphan exactly when 10 school days have passed (DEC-20, DEC-29) |
| `test_raw_to_stg` | PASSED: per entity, raw rows = accepted + quarantined, counted independently of the procs, and equal to the reconciliation row |

**Checking a test:** with the attendance `DUPLICATE` rule removed, `test_each_rule` failed (`1 failed`); restored, it passes.

## What to defend in an interview

1. **The answer key is checked row by row, not by count.** A pipeline that quarantined the wrong 12,189 rows would fail.
2. **One row, one verdict.** A row with several defects is quarantined once, under the first rule in a fixed order, so the counts add up exactly.
3. **Reject versus load-as-unknown.** Bad values are held back; a row that's valid but points to a member that hasn't arrived loads with `-1` and stays visible in quarantine until it's resolved or declared an orphan.
