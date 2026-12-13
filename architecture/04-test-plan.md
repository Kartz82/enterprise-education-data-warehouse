# 04 · Test plan

Status: **Phase 0, approved 2026-12-10.**

## 1. How tests are built

- **pytest** runs everything: Python unit tests, and integration tests against a real SQL Server (DEC-11).
- **SQL assertion scripts** live in `tests/sql/`. Each one is a query that returns **zero rows when the check passes**, and the failing rows when it doesn't. pytest runs each script and fails on any row.
- **Fault injection:** in test runs only, the runner reads `EDW_FAIL_AT_STEP=<StepName>` and raises inside that step after it has written part of its data and before it commits. This is how "kill mid-run" is simulated, the same way every time.
- **Warehouse checksum:** a SQL script computes one SHA-256 per `dw` table over its rows ordered by natural key. It leaves out surrogate key values and batch columns, and uses the natural IDs behind each key instead, because surrogate numbers can differ between two correct loads.
- **Databases:** each integration scenario deploys its own database (`EduDW_IT_<name>`) on the running server, so tests never share state. Scenarios that need the real year use it as generated; the restart scenarios (`test_resume_after_failure`, `test_failed_batch_blocks_new`, `test_late_fact`, `test_late_dimension`, and the Phase 4 watermark and re-extract tests) use the same generator at 120 students, so each needs seconds, not minutes.
- **Reports:** every phase ends with a short report: the command run, the expected result and the actual output. Only real output goes in it.

## 2. Tests by phase

| Phase | Test | Passes when |
|---|---|---|
| 1 | `test_db_connect` | pyodbc connects as `edw_etl` with settings from `.env` |
| 1 | `test_schemas_exist` | `raw`, `stg`, `dw`, `etl`, `dq` exist |
| 1 | `test_agent_running` | SQL Server Agent reports running |
| 1 | Rosetta smoke test (Mac only) | The container stays healthy while 100,000 rows are inserted and read back |
| 2 | `test_seed_determinism` | Two runs with the same seed produce identical file hashes |
| 2 | `test_calendar` | 180 school days, first and last days as in `01-sources.md` |
| 2 | `test_attendance_cap` | The attendance feed stays under 1,000,000 rows |
| 2 | `test_manifest_complete` | Every record changed by the generator is in the manifest, and nothing else is |
| 2 | `test_late_records_match_manifest` | Rows modified after their attendance date, and students whose first drop is after their enroll date, are exactly the manifest's late entries |
| 2 | `test_scd2_changes_complete` | Every attribute change between consecutive versions is in `scd2_changes`, and nothing else is |
| 3 | `test_paging_complete` | All pages together return `total_records`, each record once |
| 3 | `test_filters` | Date filters and `modified_since` / `modified_until` return exactly the matching records |
| 3 | `test_as_of` | Records modified after `as_of` are never served |
| 4 | `test_file_manifest_rules` | Each situation in `03-etl.md` § 4 gives the action in that table |
| 4 | `test_watermark_window` | The second incremental call asks for exactly the window after the first |
| 4 | `test_extract_rerun_same_batch` | Extracting twice in one batch leaves one copy in `raw` |
| 4 | `test_source_to_raw` | Source lines = raw rows + malformed lines |
| 5 | `test_each_rule` | A fixture with one bad row per rule quarantines exactly that row, under that rule |
| 5 | `test_defects_match_manifest` | The quarantined keys equal the manifest's keys for `MALFORMED_ROW`, `DUPLICATE`, `MISSING_MANDATORY`, `INVALID_CODE`, and for `ORPHAN_ID` (reported as orphans after the grace period in DEC-20) |
| 5 | `test_raw_to_stg` | Raw rows = rows accepted + rows quarantined, per entity |
| 6 | `test_scd2_history` | Each manifest `scd2_changes` entry has a version starting on its effective date; the previous version ends on that date; each ID has one current version; no versions overlap |
| 6 | `test_unknown_members` | Every dimension has its `-1` row |
| 6 | `test_fact_grain_unique` | No duplicate grain keys in any fact |
| 6 | `test_late_dimension` | A late-arriving student's fact rows load with `-1`, then carry the right `StudentKey` once the student arrives, and their quarantine copies become `Resolved` (DEC-20) |
| 6 | `test_reconciliation` | Every `etl.RowCountReconciliation` row for the batch is `Pass` |
| 7 | `test_full_equals_incremental` | A full load as of 2025-10-31 followed by an incremental load as of the last school day (`01-sources.md` § 1) gives the same warehouse checksums as one full load as of the last school day |
| 7 | `test_rerun_no_change` | `rerun` of a finished batch leaves every checksum unchanged |
| 7 | `test_resume_after_failure` | For a failure injected in an extract step, a `stg` step and a `dw` step: `resume` finishes the batch, earlier steps are `Skipped`, and the checksums equal a clean run's |
| 7 | `test_failed_batch_blocks_new` | A new batch refuses to start while the latest one is `Failed` |
| 7 | `test_late_fact` | A late attendance record lands in a later batch and fills its past date |
| 9 | Windows checklist | The SSIS master package runs end to end, the Agent job runs on schedule, and `etl.PackageEventLog` has rows. Proof: screenshots |

## 3. Definition of done → proof

| # | Definition of done (brief §10) | Proved in | By |
|---|---|---|---|
| 1 | One command rebuilds and loads a full batch on the Mac | Phase 7 | `make rebuild` run by the owner on the Mac, output in the Phase 7 report |
| 2 | Incremental batch loads only new or changed data | Phase 7 | `test_full_equals_incremental`, `test_late_fact`, plus `test_file_manifest_rules` and `test_watermark_window` from Phase 4 |
| 3 | Rerunning a batch changes nothing | Phase 7 | `test_rerun_no_change` |
| 4 | A failed run resumes from the failed step | Phase 7 | `test_resume_after_failure` |
| 5 | Every planted defect is caught, quarantined and counted (scope: A-11) | Phase 5 | `test_defects_match_manifest` |
| 6 | SCD2 history is correct for planted changes | Phase 6 | `test_scd2_history` |
| 7 | Row counts reconcile from source to dw | Phase 6 | `test_reconciliation` |
| 8 | SSIS runs end to end and is scheduled with Agent | Phase 9 | Windows checklist and screenshots |
| 9 | README with diagram, setup steps and real screenshots | Phase 10 | Review |
| 10 | You can explain every component | Every phase | The "What to defend in an interview" points, collected in Phase 10 |

## 4. What to defend in an interview

1. **The defect manifest is the answer key.** Data-quality tests compare record keys, not just counts, so a pipeline that quarantines the wrong rows can't pass by luck.
2. **"Full = full then incremental" is the strongest incremental test.** It proves that nothing is lost or doubled at the batch boundary.
3. **Failures are injected, not hoped for.** A deterministic failure at a chosen step makes the restart test repeatable.
4. **Checksums ignore surrogate numbers on purpose.** Two correct loads can number rows differently; what has to match is the content.
