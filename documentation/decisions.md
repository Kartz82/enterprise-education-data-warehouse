# Decisions log

Every major decision: the choice, the alternatives, the reason. Undecided choices are listed once, under **Open decisions**. Other files refer to entries here by ID and don't restate them.

## Open decisions

None. D1–D3 were settled at the Phase 0 gate on 2026-12-10 and are now DEC-20 to DEC-22. Phase 0 was approved the same day.

## Settled at handover (2026-12-10)

| Row | Decision |
|---|---|
| H1 | Pace: 10–12 hrs/week. |
| H3 | Build location: Claude Code on the Mac. **Replaced by DEC-21.** |
| H4 | Repo public; Claude may push to `main`. Phase gates still apply. |
| H5 | SSIS replaces the Python assessment loader on Windows → DEC-05 |
| H6 | Restart in `etl` tables with a Python runner → DEC-06 |
| H7 | README describes a generic K-12 district → A-07 |
| H8 | Windows build machine: Intel/AMD, Windows 11, admin rights |
| H9 | Project name: EDW → A-10 |
| H10 | SQL Server 2022, pinned to one CU → DEC-02 |

## Design decisions (Phase 0, approved 2026-12-10)

**DEC-01 · Five schemas: `raw`, `stg`, `dw`, `etl`, `dq`.** Alternatives: three layers with logging in `dw`. Reason: run control and data quality are separate concerns with their own consumers (the runbook and the Power BI data-quality page).

**DEC-02 · SQL Server 2022, container image pinned to one CU tag.** Alternatives: `2022-latest`; SQL Server 2025. Reason: a pinned tag makes the Windows install matchable (same CU or newer). 2025 has reported crashes under Rosetta on macOS 26. Fallback if 2022 fails on the Mac: OrbStack.

**DEC-03 · Students as daily deltas; schools, teachers and courses as full snapshots.** Alternatives: daily full student snapshots. Reason: deltas are how student systems usually export, and snapshots of 5,000 students every day would double the volume under Rosetta.

**DEC-04 · As-of time travel.** Files carry a drop date and the API serves only records modified up to its `as_of`. Alternatives: generate separate datasets per batch. Reason: one generated year can be replayed as any sequence of batches, which the Phase 7 tests rely on.

**DEC-05 · On Windows, SSIS extracts assessments into `raw.Assessment` with the same contract as the Python loader.** Alternatives: SSIS does `raw` → `stg`; SSIS goes straight to `stg`. Reason: one downstream path, so reconciliation and DQ stay identical on both machines.

**DEC-06 · Restart state lives in `etl.BatchRun` and `etl.StepRun`; the Python runner uses it on the Mac and the SSIS master package uses the same tables on Windows.** Alternatives: a shell script with SQL-only restart; SSIS as the only orchestrator. Reason: one restart design, provable on the Mac before SSIS exists.

**DEC-07 · `stg.Student` and `stg.School` keep every version (natural ID + EffectiveDate); SCD2 builds `ValidTo` with `LEAD()`.** Alternatives: keep only the latest row in `stg`. Reason: a batch spanning several drops would otherwise lose intermediate versions.

**DEC-08 · Data-quality rules are written set-based in each `stg` proc and listed in `dq.Rule`.** Alternatives: a generic rule engine running SQL stored in a table. Reason: dynamic SQL adds injection and debugging risk for no gain at this size.

**DEC-09 · `raw` columns are all `nvarchar`.** Alternatives: typed `raw`. Reason: typing errors become quarantined rows with a reason, instead of failed loads.

**DEC-10 · Facts keep the natural ID in their primary key.** Alternatives: surrogate keys only. Reason: unresolved rows (`-1`) must stay unique and findable for re-keying.

**DEC-11 · pytest plus SQL assertion scripts; no tSQLt.** Alternatives: tSQLt. Reason: one test runner for Python and SQL; tSQLt would add a framework install to both machines.

**DEC-12 · Rowstore indexes only.** Alternatives: a nonclustered columnstore on `FactAttendance`. Reason: under a million rows, the covering index answers the dashboard query; columnstore can be added later if it's needed.

**DEC-13 · Courses carry `SchoolID` and `TeacherID`.** Alternatives: no teacher link. Reason: without it, `DimTeacher` joins to no fact.

**DEC-14 · Every descriptive attribute in the SCD2 dimensions is Type 2.** Alternatives: mixed Type 1 and Type 2 attributes. Reason: simpler to load, test and explain; a name correction creates a version, which is acceptable here.

**DEC-15 · The API watermark is on `ModifiedAt` and moves in the same transaction as the raw rows.** Alternatives: a watermark on attendance date. Reason: late and corrected records are found by when they changed.

**DEC-16 · A file re-dropped under the same name with new content is loaded again as a correction.** Alternatives: reject it. Reason: real feeds re-send corrected files; the manifest keeps both versions.

**DEC-17 · A failed reconciliation fails the batch.** Alternatives: log a warning only. Reason: counts that don't add up mean rows were lost or doubled, and the next batch shouldn't build on that.

**DEC-18 · Malformed CSV lines are quarantined by the loader, before `raw`, on both machines.** Alternatives: load them into `raw` and fail later. Reason: a line with the wrong field count can't be split into columns, and this gives the SSIS Conditional Split real rows to route.

**DEC-19 · The pipeline uses a least-privilege login `edw_etl`; `sa` is used only for setup.** Alternatives: run everything as `sa`. Reason: standard practice, and an easy interview question.

## Settled at the Phase 0 gate (2026-12-10)

**DEC-20 · A fact whose student, course or school hasn't arrived loads with key `-1`, gets re-keyed later, and is reported as an orphan after 10 school days.** Alternatives: park the row and retry; `-1` forever with no fix-up. Reason: matches brief §5.3, never hides or drops a row, makes late dimensions fixable, and keeps orphans visible. Decided by structured analysis at the owner's request.

**DEC-21 · Phases 1–7 are built and tested in the cloud workspace, where SQL Server 2022 runs natively.** The workspace needs `mcr.microsoft.com` and `packages.microsoft.com` reachable. The Mac is proven by two checks the owner runs: the Rosetta smoke test in Phase 1 and `make rebuild` in Phase 7. Alternatives: Claude Code on the Mac (handover H3); Claude writes and the owner runs. Reason: real run results without a round trip for every command. Chosen by the owner.

**DEC-22 · Claude creates the public repo `Kartz82/enterprise-education-data-warehouse` in the owner's browser, then attaches it to the build workspace with push access.** Alternatives: the owner creates it; the owner pushes from the Mac. Chosen by the owner.

## Settled in Phase 2 (2026-12-11)

**DEC-23 · The manifest keeps `generated_at`; determinism is checked on the source files byte for byte and on the manifest minus `generated_at`.** Alternatives: drop the field; derive a fixed timestamp from the seed. Reason: the timestamp is real audit information, and every byte a loader reads is still proven identical. Byte identity holds for the same Faker version, so `requirements.txt` pins Faker exactly. Decided by Claude as test architect, at the owner's request (ART v2).

**DEC-24 · Defects are sampled independently, so one row can carry several.** Each manifest entry has a `row`, and entries on the same row are one row with several codes. The pipeline judges such a row by the rule order in `03-etl.md` § 5: a row is quarantined once, under the first rule it fails, and the Phase 5 tests compare on that basis. Two defects on one row never change the same field. Alternatives: at most one defect per row. Reason: closer to real feeds. Chosen by the owner.

**DEC-25 · On dimension feeds (students, schools, teachers, courses), `MISSING_MANDATORY`, `INVALID_CODE` and `MALFORMED_ROW` go on an extra corrupted copy of an existing row, placed right after it. On facts (attendance, assessments) they change the row in place. `ORPHAN_ID` changes a student row in place, and only for students with a single version.** Alternatives: corrupt the real row everywhere. Reason: a rejected student, teacher or course row would remove that member, and every fact pointing to it would become an orphan the manifest doesn't list, so Phase 5 couldn't match the quarantine to the manifest. A re-sent bad copy is also a realistic feed error.

## Settled in Phases 4–7 (2026-12-12)

Decided by Claude while building, at the owner's request to continue without stopping (ART v2): each one was the call a data engineer would make, and is recorded here so it can be reviewed.

**DEC-26 · A `full` batch is the first load of an empty warehouse; it refuses if any batch exists. Starting over is `make rebuild`.** An `incremental` batch needs an earlier batch and an `AsOfDate` no earlier than the latest one. Alternatives: `full` reloads everything into a populated warehouse. Reason: a full reload on top of existing data would collide with the file manifest's proof that a file is loaded once, and "start over" is already one command.

**DEC-27 · The watermark moves to the window's end (`AsOfDate 23:59:59.999`), and `etl.Watermark.PreviousValue` keeps the value before this batch moved it.** A repeated extract inside the same batch asks for the same window again. Alternatives: the highest `ModifiedAt` received; no previous value. Reason: back-to-back windows meet exactly, and an extract retried after a crash can't skip or double a window.

**DEC-28 · A student's first SCD2 version starts on `EnrollDate` when that's earlier than the drop that carried it.** Later versions start on their drop date. Alternatives: every version starts on its drop date. Reason: a late-arriving student's earlier attendance then finds its version. In one load it resolves at once; across batches it loads with `-1` and is re-keyed (DEC-20).

**DEC-29 · The orphan grace period is counted in school days from the record's own date (`dq.Quarantine.RecordDate`: attendance date, test date or extract date) to the batch's `AsOfDate`.** Alternatives: count from when the row was loaded. Reason: it depends only on the data, so a full load and a sequence of incremental loads report the same orphans.

**DEC-30 · Reconciliation checks content from stg to dw, not "rows written".** SCD2 dimensions: the dw versions equal the stg version chain (`stg.vSchoolVersion`, `stg.vStudentVersion`, shared with the loads) with no extra versions. Type 1: dw rows carry the batch's `RowHash`. Facts: fact rows equal the batch's stg rows. `etl.RowCountReconciliation` gets an `ExpectedDwRows` column. Alternatives: compare rows inserted or updated. Reason: a rerun writes nothing yet must still pass, and a write count can't tell a no-op from a loss.

**DEC-31 · ODBC connection pooling is off.** Alternatives: keep pooling and reset sessions. Reason: a pooled connection came back with the previous user's implicit-transaction state, so a proc's `COMMIT` only lowered `@@TRANCOUNT` and its writes stayed open, which blocked readers. Opening a connection costs milliseconds here.

**DEC-32 · Rerunning a batch re-evaluates its data-quality rules against the warehouse as it is now.** A row that was unknown when the batch first ran, and whose member has since arrived, is no longer copied to quarantine on rerun. Alternatives: freeze the original quarantine. Reason: `raw` is the replay layer and the warehouse result is what must not change; the warehouse checksums prove it doesn't.

## Settled in Phase 8 (2026-12-12)

**DEC-33 · The schema freeze is a file and a test.** `sql/schema_freeze.json` fingerprints every table, column, type, key, check constraint, index and filter, and the names and parameters of every view and proc in the five schemas. `test_schema_frozen` deploys a fresh database and fails on any difference; `make freeze-check` compares the running one. Changing the schema after Phase 8 means rewriting the file (`python -m utilities.schema --write`) together with an amendment that says why. Alternatives: a written promise not to change it. Reason: a freeze nobody checks isn't one.

**DEC-34 · EduDW moves as a checksummed `.bak` with a proof file, restored and verified by command.** `make backup` takes a compressed `BACKUP … WITH CHECKSUM`, checks it with `RESTORE VERIFYONLY`, and writes `EduDW.bak.json`: the file's SHA-256, the source build, every table's row count, the warehouse checksums, the schema and the batches. On Windows, `python -m utilities.backup restore` restores into the instance's default folders and maps the `edw_etl` user to a login there (logins live in `master` and don't travel in a `.bak`); `verify` recomputes the proof. Alternatives: restore by hand in SSMS and eyeball it. Reason: "it restored" should mean "it's the same warehouse", shown by numbers.

**DEC-35 · The SSIS master package runs Python and proc steps through `python -m orchestration.step` (via `ssis\run_step.cmd`), and only the assessment extract as an SSIS Data Flow.** The command records each attempt in `etl.StepRun` exactly as the Python runner does, including the row counts reconciliation reads. Alternatives: Execute SQL Tasks that map each proc's result set into `etl.usp_EndStep`. Reason: one bookkeeping path on both machines; `test_step_command_matches_runner` proves a step-by-step batch builds the same warehouse as the runner. The Data Flow stays the SSIS showcase (DEC-05).
