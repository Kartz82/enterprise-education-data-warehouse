# Phase 7 report: runner, restart, incremental proofs

Run 2026-12-12 in the cloud build workspace (DEC-21). Only real output is quoted below.

## What was built

| Path | Role |
|---|---|
| `python/orchestration/run.py` | `full`, `incremental`, `resume`, `rerun --batch-id`; order from `etl.Step`; every attempt in `etl.StepRun`; fault injection with `EDW_FAIL_AT_STEP` |
| `python/orchestration/rebuild.py`, `make rebuild` | Definition of done #1: redeploy, generate, API in-process, full batch, then the proof |
| `python/validation/checksum.py` | One SHA-256 per dw table, natural IDs in place of surrogate keys |
| `python/mock_api/serve.py` | `ApiServer`: the API in a background thread, for `make rebuild` and the tests |
| `Makefile` | `rebuild`, `full`, `incremental`, `resume`, `rerun` |

## `make rebuild` (workspace)

```
1/4 Redeploying EduDW from scratch ... Deployed 34 scripts
2/4 Generating the sources
3/4 Full batch as of 2026-06-01 ... Batch 1 succeeded
4/4 Checking the result
  dw.FactAttendance      899,096 rows
  Reconciliation: Assessment Pass, Attendance Pass, Course Pass, School Pass, Student Pass, Teacher Pass
  Defect manifest: 12189 planted rows expected in quarantine, 12189 found, 0 mismatches
Rebuild succeeded in 105 s (batch 1)
```

## Tests

| Test | Result |
|---|---|
| `test_full_equals_incremental` | PASSED: full as of 2025-10-31, then incremental as of 2026-06-01, gives the same checksums for all 8 dw tables as one full load as of 2026-06-01 |
| `test_rerun_no_change` | PASSED: rerunning the latest batch, then the first one, from raw (with no API available) leaves every checksum unchanged; both batches stay `Succeeded` and reconciled |
| `test_resume_after_failure` ×3 | PASSED for a failure injected in `ExtractAttendance`, `stg.usp_LoadAttendance` and `dw.usp_LoadFactAttendance`: `resume` finishes the batch (`ResumeCount` 1), earlier steps get `Skipped`, the failed step's second attempt succeeds, later steps run once, and checksums and raw counts equal a clean run's |
| `test_failed_batch_blocks_new` | PASSED: a new batch is refused while the latest is `Failed`; after `resume` it starts |
| `test_late_fact` | PASSED: an attendance record about October, modified in November, is absent after the October batch and fills its October date in the next batch |

Whole suite: `40 passed` (unit) and `23 passed, 1 deselected in 360.39s` (integration).
**Checking a test:** with `resume` rerunning every step instead of skipping finished ones, `test_resume_after_failure` failed (`1 failed`); restored, it passes.

## Still open for Phase 7

Definition of done #1 is proved by the owner running `make rebuild` on the Mac (DEC-21). Phase 7 is done when that run ends with `Rebuild succeeded`.

## What to defend in an interview

1. **Full = full then incremental.** Matching checksums prove nothing is lost or doubled at a batch boundary, including late facts and late students.
2. **Restart lives in the data.** `etl.StepRun` says what succeeded; every step is safe to run twice; `resume` skips what's done. Failures are injected at a fixed point, so the test is repeatable.
3. **Rerun never touches the source.** It reprocesses from raw, which is why it can run with the API switched off and still change nothing.
