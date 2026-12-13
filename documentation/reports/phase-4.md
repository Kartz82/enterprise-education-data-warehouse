# Phase 4 report: loaders into raw

Run 2026-12-12 in the cloud build workspace (DEC-21). Only real output is quoted below.

## What was built

| Path | Role |
|---|---|
| `sql/raw/01_tables.sql` | `raw.School`, `Teacher`, `Course`, `Student`, `Attendance`, `Assessment`: all text, batch and source columns, `ix_raw_*_BatchID` |
| `sql/etl/01_tables.sql`, `02_seed_steps.sql` | `etl.Step` (the 21-step catalog), `BatchRun`, `StepRun`, `Watermark`, `FileManifest`, `RowCountReconciliation`, `PackageEventLog` |
| `sql/dq/01_tables.sql`, `02_seed_rules.sql` | `dq.Rule` (34 rules), `RuleResult`, `Quarantine` |
| `sql/procedures/etl.usp_*` | `StartBatch`, `ReopenBatch`, `StartStep`, `EndStep`, `EndBatch`, `StepSucceeded` (for SSIS) |
| `python/ingestion/files.py` | CSV loader: file manifest with SHA-256, malformed lines quarantined before raw (DEC-18), one transaction per file |
| `python/ingestion/api.py` | API loader: all pages, count checked against `total_records`, raw rows and watermark in one transaction (DEC-15, DEC-27) |

## Extract on the real year (`make rebuild`, batch 1)

```
ExtractSchools       in=41      out=41      rejected=0   0.1s
ExtractTeachers      in=251     out=251     rejected=0   0.0s
ExtractCourses       in=151     out=151     rejected=0   0.0s
ExtractStudents      in=5363    out=5358    rejected=5   1.1s
ExtractAttendance    in=909042  out=909042  rejected=0  40.1s
ExtractAssessments   in=26587   out=26561   rejected=26  0.8s
```

The 5 + 26 malformed lines are the manifest's `MALFORMED_ROW` lines.

## Tests

| Test | Result |
|---|---|
| `test_file_manifest_rules` | PASSED: new file loaded; same name and hash ignored with no new row; new name with identical content `SkippedDuplicate`; same name, new content loaded again as a correction; a later drop invisible until its date |
| `test_watermark_window` | PASSED: batch 2 asks from batch 1's `modified_until` (`2025-10-31T23:59:59.999`); together the two batches hold exactly the records modified by 2025-12-19, none twice |
| `test_extract_rerun_same_batch` | PASSED: every extract run twice in one batch leaves the same raw, quarantine and manifest counts, and the same API window |
| `test_source_to_raw` | PASSED: on the real year, file lines = raw rows + malformed lines for every feed; API records = raw rows |

Run in the full suite: `23 passed, 1 deselected in 360.39s`.
**Checking a test:** with the watermark ignored (every window from 1900), `test_watermark_window` failed (`1 failed`); restored, it passes.

## What to defend in an interview

1. **A file is loaded once, provably.** The manifest keys on name and SHA-256: a re-sent identical file is ignored, a corrected one is loaded again, and a copy under a new name is recorded and skipped.
2. **The watermark can't run ahead of the data.** It moves in the same transaction as the rows, and a retry in the same batch asks for the same window again (`PreviousValue`).
3. **Malformed lines never reach raw.** A line with the wrong field count can't be split into columns, so the loader quarantines the whole line with its file and line number.
