# 03 · ETL design

Status: **Phase 0, approved 2026-12-10.**

## 1. Step catalog

`etl.Step` holds this list. Both runners (the Python CLI on the Mac, the SSIS master package on Windows) run the steps in this order.

| Order | Step | Type | Target |
|---|---|---|---|
| 10 | `ExtractSchools` | Python | `raw.School` |
| 20 | `ExtractTeachers` | Python | `raw.Teacher` |
| 30 | `ExtractCourses` | Python | `raw.Course` |
| 40 | `ExtractStudents` | Python | `raw.Student` |
| 50 | `ExtractAttendance` | Python | `raw.Attendance` |
| 60 | `ExtractAssessments` | Python on the Mac, SSIS Data Flow on Windows (DEC-05). The deploy script sets this row's `StepType` for the machine. | `raw.Assessment` |
| 110–160 | `stg.usp_LoadSchool`, `…Teacher`, `…Course`, `…Student`, `…Attendance`, `…Assessment` | Proc | `stg.*`, `dq.*` |
| 210–240 | `dw.usp_LoadDimSchool`, `…DimTeacher`, `…DimCourse`, `…DimStudent` | Proc | Dimensions |
| 310 | `dw.usp_LoadFactEnrollment` | Proc | `dw.FactEnrollment` |
| 320 | `dw.usp_LoadFactAttendance` | Proc | `dw.FactAttendance` |
| 330 | `dw.usp_LoadFactAssessment` | Proc | `dw.FactAssessment` |
| 340 | `dw.usp_ResolveLateArrivingKeys` | Proc | Facts with `-1` keys, `dq.Quarantine` (DEC-20) |
| 410 | `etl.usp_Reconcile` | Proc | `etl.RowCountReconciliation` |

Run-control procs, called by both runners around every step: `etl.usp_StartBatch`, `etl.usp_StartStep`, `etl.usp_EndStep`, `etl.usp_EndBatch`.

## 2. Runner commands (Mac)

| Command | What it does |
|---|---|
| `make rebuild` | The one command in Definition of done #1: starts the container, drops and recreates `EduDW`, deploys all SQL, generates the data, starts the API, runs a full batch as of the last school day |
| `python -m orchestration.run full --as-of <date>` | Full batch into the existing database |
| `python -m orchestration.run incremental --as-of <date>` | Loads only files and API records that are new since the last successful batch |
| `python -m orchestration.run resume` | Continues the latest failed batch from its failed step |
| `python -m orchestration.run rerun --batch-id <n>` | Reprocesses a finished batch from its `raw` rows, from step 110 on |

## 3. Restart and idempotency

**Batch rules**

- A new batch can't start while the latest one is `Failed`. It has to be resumed first. This stops a second batch from moving the watermark past data the failed one never loaded.
- `resume` reads `etl.StepRun` for the failed batch. Steps that already succeeded get a `Skipped` row. The first step that didn't succeed runs again as the next attempt. `ResumeCount` goes up by one.
- `rerun` reprocesses a finished batch from the `raw` rows it already received. `raw` is the replay layer: it is never re-extracted.

**Every step is safe to run twice**

| Step kind | How |
|---|---|
| File extract | One transaction per file: delete this batch's raw rows and `MALFORMED_ROW` quarantine rows for the file, insert, write the manifest row, commit. |
| API extract | One transaction: delete this batch's raw attendance rows, insert all pages, move the watermark, commit. The watermark never moves without the rows. |
| `stg` procs | Delete this batch's `dq.Quarantine` and `dq.RuleResult` rows for the entity's own rules (every rule except `MALFORMED_ROW`, which belongs to the extract), re-evaluate the rules, then MERGE on the natural key. |
| `dw` procs | MERGE on the natural key or grain. SCD2 inserts a version only when `RowHash` differs from the version before it. |
| Every proc | `TRY…CATCH` with `THROW`, and one transaction around the writes, so a failure leaves nothing half-written. |

Result: running the same batch twice leaves `dw` unchanged. The test plan proves this with table checksums.

Built in Phase 7 (`python/orchestration/run.py`): a `full` batch is the first load of an empty warehouse (DEC-26); a rerun re-evaluates the data-quality rules against the warehouse as it is now (DEC-32). `make rebuild` redeploys, generates, serves the API in-process and runs a full batch, then prints the reconciliation and the quarantine compared with the defect manifest.

## 4. Incremental loads

**CSV files: file manifest**

| Situation | Action |
|---|---|
| New file name, new content | Load. Manifest row `Loaded`. |
| Same name and same SHA-256 as an earlier load | Already loaded. Ignored, no new row. |
| Same name, different SHA-256 | Treated as a corrected re-drop: loaded again as a new manifest row (DEC-16). |
| New name, but content identical to a loaded file | Not loaded. Manifest row `SkippedDuplicate`. |
| Drop date after the batch's `AsOfDate` | Not visible yet (DEC-04). |

**Attendance API: watermark**

- Window: `modified_since = WatermarkValue` (exclusive) to `modified_until = AsOfDate 23:59:59.999` (inclusive). The first run starts from `1900-01-01`.
- The loader pages until `total_pages`. It checks that the rows received equal `total_records`, or fails the step.
- The watermark is moved inside the same transaction as the raw insert (§ 3).

**Facts**

Facts are MERGEd on their grain: new rows are inserted, changed rows are updated (an attendance correction), and nothing is deleted, because the sources never delete. A late-arriving attendance record lands in a later batch and fills its past date.

## 5. Data quality

Rules are written set-based inside each `stg` proc and listed in `dq.Rule` (DEC-08). Each rule writes one `dq.RuleResult` row per batch. What happens to a failing row depends on the rule's severity:

- **Reject:** the row goes to `dq.Quarantine` with Disposition `Rejected`, its rule code and the reason, and isn't loaded.
- **Flag:** the row loads normally and is only counted in `dq.RuleResult`.
- **UnknownMember** (the referential rules, DEC-20): the row loads with key `-1`, and a copy goes to `dq.Quarantine` with Disposition `LoadedAsUnknown`. Step 340 re-keys it once its member arrives and sets the copy to `Resolved`. A row still at `-1` after 10 school days is reported as an orphan (Disposition `Orphan`) and stays loaded.

| Rule code pattern | Type | Severity | What happens to the row | Catches planted defect |
|---|---|---|---|---|
| `<ENT>_MALFORMED_ROW` (wrong number of fields), checked by the **loader** before `raw` | Validity | Reject | Quarantined with the whole line in `PayloadJson` and no `RawRowID`; never reaches `raw` | `MALFORMED_ROW` |
| `<ENT>_MISSING_MANDATORY` | Completeness | Reject | Quarantined, not loaded | `MISSING_MANDATORY` |
| `<ENT>_TYPE_CAST` (a value that doesn't convert to its type) | Validity | Reject | Quarantined, not loaded | Part of `INVALID_CODE` |
| `STU_INVALID_GRADE`, `STU_INVALID_STATUS`, `STU_EXIT_BEFORE_ENROLL`, `ATT_INVALID_STATUS`, `ASM_INVALID_SUBJECT`, `ASM_SCORE_OUT_OF_RANGE` | Validity | Reject | Quarantined, not loaded | `INVALID_CODE` |
| `<ENT>_DUPLICATE` (same natural key and same payload within a batch) | Uniqueness | Reject | The lowest `RawRowID` is kept, the copies are quarantined | `DUPLICATE` |
| `ATT_UNKNOWN_STUDENT`, `ASM_UNKNOWN_STUDENT`, `ASM_UNKNOWN_COURSE`, `STU_UNKNOWN_SCHOOL` | Referential | UnknownMember | Loaded with `-1`, copied to quarantine, re-keyed or reported as an orphan | `ORPHAN_ID`, `LATE_ARRIVING_DIM` |
| `ATT_LATE_ARRIVING` (`ModifiedAt` more than 2 days after `AttendanceDate`) | Timeliness | Flag | Loaded normally, counted | `LATE_ARRIVING_FACT` |

`<ENT>` is `STU`, `ATT`, `ASM`, `SCH`, `TCH` or `CRS`. Rules run in the order of the table, and a row is quarantined once, under the first rule it fails.

The `SCD2_*` entries in the manifest aren't defects: they are attribute changes, checked by the SCD2 history test, not by the quarantine (A-11).

## 6. Reconciliation

`etl.usp_Reconcile` writes one row per entity per batch into `etl.RowCountReconciliation`. The batch fails if any check fails.

| Check | Rule |
|---|---|
| Source → raw | `SourceRows` (lines in the file, or the API's `total_records`) = `RawRows` + `ExtractRejectedRows` (malformed lines) |
| Raw → stg | `RawRows` = `StgRows` (rows accepted) + `QuarantinedRows` (rows from `raw` held out of the load: Disposition `Rejected`). Rows loaded with a `-1` key count as accepted. `DuplicateRows` is shown separately and is part of `QuarantinedRows`. |
| Stg → dw, facts | `DwRows` (rows inserted or updated) = distinct grain keys accepted in the batch |
| Stg → dw, SCD2 dims | `DwRows` (versions inserted) = accepted rows whose `RowHash` differs from the version before them |
| Stg → dw, Type 1 dims | `DwRows` (rows inserted or updated) = accepted rows that are new or whose `RowHash` changed |

## 7. Windows: SSIS

- The master package calls `etl.usp_StartBatch`, then the steps in catalog order, then `etl.usp_EndBatch`. Before each step, an Execute SQL Task asks whether the step already succeeded in this batch, and a precedence constraint skips it if so. That gives SSIS the same resume behavior as the Python runner.
- The Python steps run through Execute Process Tasks calling the same scripts, with the batch ID passed as an argument.
- `ExtractAssessments` is a Data Flow that does exactly what the Python loader does: Flat File Source reading each line whole → Derived Column counting the fields → **Conditional Split**: a wrong field count goes to `dq.Quarantine` as `ASM_MALFORMED_ROW`; a right count is split into columns with `TOKEN()`, gets `BatchID`, `SourceFile`, `SourceRowNumber` and `LoadedAt`, passes a **Row Count**, and lands in `raw.Assessment` as text. Everything else is checked later by `stg.usp_LoadAssessment`, the same as on the Mac.
- `OnPreExecute`, `OnPostExecute`, `OnError` and `OnWarning` event handlers write to `etl.PackageEventLog`.
- A SQL Server Agent job runs the master package nightly.

## 8. Accounts and configuration

- `sa` is used only by `sql/00_setup`. The pipeline uses the login `edw_etl`, which can read and write data and execute the procs, but can't change the schema.
- Secrets come only from `.env` (git-ignored). `.env.example` is committed with these names:

```
MSSQL_SA_PASSWORD=
ETL_LOGIN_PASSWORD=
EDW_DB_HOST=localhost
EDW_DB_PORT=1433
EDW_DB_NAME=EduDW
EDW_API_URL=http://localhost:8000
EDW_LANDING_DIR=./datasets/landing
```

## 9. What to defend in an interview

1. **Restart lives in the data, not in the tool.** `etl.StepRun` records what succeeded. Each step is idempotent within its batch, so resuming just means skipping what's done and redoing the rest.
2. **The watermark moves in the same transaction as the rows.** A crash can't leave a watermark pointing past data that was never committed.
3. **Raw is the replay layer.** Reprocessing a batch never calls the source again, so a rerun is deterministic.
4. **Reconciliation is an equation, not a report.** Every row is either accepted or quarantined, and the batch fails when the numbers don't add up.
5. **Late data has two kinds.** A late fact is valid and just fills its past date; a late dimension member needs a key fix-up (DEC-20).
