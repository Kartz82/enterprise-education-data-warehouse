# Phase 8 report: Windows handoff (gate)

Run 2026-12-12 in the cloud build workspace (DEC-21). Only real output is quoted below.
The brief's deliverables for this gate: schema frozen, `.bak` made, step-by-step Windows checklist written.

## What was built

| Path | Role |
|---|---|
| `sql/schema_freeze.json`, `python/utilities/schema.py`, `make freeze-check` | The frozen schema: 305 columns, 60 indexes, 16 foreign keys, 12 check constraints, 23 views and procs (DEC-33) |
| `python/utilities/backup.py`, `make backup` | `create` (Mac), `restore` and `verify` (Windows) (DEC-34) |
| `python/orchestration/step.py`, `ssis/run_step.cmd` | One step of an existing batch: what the SSIS master package calls (DEC-35) |
| `python -m validation.checksum --db A --other B` | Compares two warehouses table by table |
| `documentation/checklists/windows-phase9.md` | The three Windows sessions, step by step, each with its "done when" |
| `documentation/checklists/mac-phase7.md` | The Mac run that closes Phase 7 |

## Backup and restore (workspace)

```
$ python -m utilities.backup create
Wrote datasets/backup/EduDW.bak (76,619,776 bytes, sha256 8732bd075238f342…) from SQL Server 16.0.4335.5 CU28
$ EDW_DB_NAME=EduDW_Restored python -m utilities.backup restore --bak /var/opt/mssql/data/EduDW.bak
Restored EduDW_Restored from /var/opt/mssql/data/EduDW.bak and mapped edw_etl.
$ EDW_DB_NAME=EduDW_Restored python -m utilities.backup verify --proof datasets/backup/EduDW.bak.json
Restored database matches the backup proof: row counts, warehouse checksums, schema freeze and batches.
$ python -m validation.checksum --db EduDW --other EduDW_Restored
FactAttendance   4264c2138e0b06e6…   899,096 rows   4264c2138e0b06e6…   899,096 rows  same
… every table: same
```

The restore creates the `edw_etl` login when the server doesn't have one; that statement was tested separately with a throwaway login and a password containing a quote, then the login was dropped.
The Windows install needs SQL Server 2022 at build 16.0.4335.5 or newer: CU28 (KB5125472) plus the security update KB5133578, released 8 December 2026.

## Tests

| Test | Result |
|---|---|
| `test_schema_frozen` | PASSED: a fresh deploy matches the freeze file exactly |
| `test_backup_restore_roundtrip` | PASSED: a backup restored under another name has the same row counts, checksums, schema and batches |
| `test_step_command_matches_runner` | PASSED: a batch driven one step at a time, as SSIS will, gives the same warehouse checksums as the Python runner |

## The backup for Windows (Mac, 2026-12-13)

`make backup` → `Wrote datasets/backup/EduDW.bak (76,857,344 bytes, sha256 e8f609c33d91668c…) from SQL Server 16.0.4335.5 CU28`.
Full SHA-256: `e8f609c33d91668c1c2d67987918fd989e97aac72ed59832349370145e157611`. This is the file the Windows restore uses; its proof file
matches the workspace build on every warehouse checksum and row count (Phase 7 report).

## Gate: what the owner decides

1. Upload `EduDW.bak` and `EduDW.bak.json` from the Mac to the Drive folder `EDW` (`windows-phase9.md`, "Before session 1").
2. Approve this gate and book the Windows sessions.

## What to defend in an interview

1. **A freeze you can test.** The schema is a fingerprint in the repo, and a fresh deploy is compared with it, so "frozen" can't quietly drift.
2. **A restore is proved, not assumed.** The proof file travels with the `.bak`; on Windows the same numbers are recomputed and compared.
3. **Two orchestrators, one bookkeeping path.** SSIS calls the same step command the Mac runner uses, so restart, reconciliation and logging behave the same on both machines. The final Windows check compares the SSIS-built warehouse with the Mac one.
