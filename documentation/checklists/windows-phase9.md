# Windows checklist: Phase 9 (SSIS and SQL Server Agent)

Written in Phase 8 for the sessions on the Windows laptop (Intel/AMD, Windows 11, admin rights; handover H8).
Three sessions: **1** install and restore (about 2 hours), **2** SSIS packages (about 3 hours, built live with Claude),
**3** Agent job, acceptance run and screenshots (about 2 hours). Commands are PowerShell, run from the repo folder
unless a step says otherwise. Passwords go into `.env` only, never into chat.

## Before session 1, on the Mac

1. `make rebuild`, then `make backup`. The last line names `datasets/backup/EduDW.bak` and its proof file `EduDW.bak.json`.
2. Upload both files to a Google Drive folder named `EDW`.

## Session 1: install and restore

| # | Step | Done when |
|---|---|---|
| 1 | Settings → System → About. | "System type" says x64-based processor. If it says ARM, stop: SSIS isn't reliable there. |
| 2 | Install **SQL Server 2022 Developer**. Choose Custom. Features: Database Engine Services, Integration Services. Instance: Default (`MSSQLSERVER`). Server configuration: SQL Server Agent startup type **Automatic**. Authentication: **Mixed Mode**, with a strong `sa` password. | Setup finishes without errors. |
| 3 | Install **Cumulative Update 28** (KB5125472), then the **security update KB5133578** (or anything newer). | In SSMS, `SELECT SERVERPROPERTY('ProductVersion')` returns `16.0.4335.5` or higher. The backup came from that build, and a restore needs the same build or newer. |
| 4 | Install **SSMS** (current), **Microsoft ODBC Driver 18 for SQL Server (x64)**, **Python 3.12 (64-bit)** with "Add python.exe to PATH" ticked, and **Git for Windows**. | `python --version` shows 3.12; `git --version` works. |
| 5 | `mkdir C:\EDW; cd C:\EDW; git clone https://github.com/Kartz82/enterprise-education-data-warehouse.git; cd enterprise-education-data-warehouse` | The repo is in `C:\EDW\enterprise-education-data-warehouse`. |
| 6 | `python -m venv .venv; .\.venv\Scripts\Activate.ps1; pip install -r requirements.txt` | Ends without errors. If PowerShell refuses the script, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once. |
| 7 | `copy .env.example .env`, then open `.env` in Notepad: `MSSQL_SA_PASSWORD` = the password from step 2; `ETL_LOGIN_PASSWORD` = a new strong password. Leave the other lines. | `.env` saved. Git ignores it. |
| 8 | In SSMS, run `SELECT SERVERPROPERTY('InstanceDefaultBackupPath')`. Download `EduDW.bak` from Drive into **that folder**, so the SQL Server service can read it. Download `EduDW.bak.json` into the repo's `datasets\backup\` folder. | Both files in place. |
| 9 | `$env:PYTHONPATH = "python"` then `python -m utilities.backup restore --bak "<that folder>\EduDW.bak"` | `Restored EduDW from … and mapped edw_etl.` |
| 10 | `python -m utilities.backup verify` | `Restored database matches the backup proof: row counts, warehouse checksums, schema freeze and batches.` **Screenshot.** |
| 11 | SQL Server Configuration Manager → SQL Server Services → **SQL Server Agent (MSSQLSERVER)**: Start, Start Mode Automatic. | Running. In SSMS, SQL Server Agent shows a green arrow. |

## Session 2: SSIS packages (with Claude)

| # | Step | Done when |
|---|---|---|
| 12 | Install **Visual Studio 2022 or 2026 Community** with the "Data storage and processing" workload, then the **SQL Server Integration Services Projects 2022+** extension (version 2.2 or later) from the Visual Studio Marketplace (A-03). It's 64-bit only. | New Project lists "Integration Services Project". |
| 13 | Create the SSIS project in the repo's `ssis\` folder, named `EDW.SSIS`. Add an OLE DB connection manager to `localhost` / `EduDW_SSIS`. | Project builds. |
| 14 | `ExtractAssessments.dtsx`: the Data Flow in `03-etl.md` § 7 (Flat File Source reading whole lines, Derived Column counting fields, Conditional Split, malformed lines to `dq.Quarantine` as `ASM_MALFORMED_ROW`, `TOKEN()` split, Row Count, OLE DB Destination `raw.Assessment`). It records `RowsIn` through `etl.usp_EndStep`, as the Python loader does. | Built with Claude, step by step. |
| 15 | `Master.dtsx`: Execute SQL `etl.usp_StartBatch` (Orchestrator `SSIS`). Then, for each row of `etl.Step` in order: Execute SQL `etl.usp_StepSucceeded`, and skip the step if it already succeeded. Every step except `ExtractAssessments` runs through an Execute Process Task calling `ssis\run_step.cmd <BatchID> <StepName>`: it records the attempt and the row counts reconciliation reads, exactly as on the Mac. `ExtractAssessments` calls the Data Flow package between `etl.usp_StartStep` and `etl.usp_EndStep`. On a failed step, call `etl.usp_EndBatch` with `Failed`; at the end, with `Succeeded`. The package takes two parameters: `BatchType` and `AsOfDate`. | Built with Claude. |
| 16 | Event handlers on `Master.dtsx`: `OnPreExecute`, `OnPostExecute`, `OnError`, `OnWarning`, each an Execute SQL inserting into `etl.PackageEventLog`. | Built with Claude. |

## Session 3: acceptance, Agent job, screenshots

| # | Step | Done when |
|---|---|---|
| 17 | `$env:EDW_DB_NAME = "EduDW_SSIS"; python -m utilities.deploy` then, in SSMS on `EduDW_SSIS`: `UPDATE etl.Step SET StepType = 'SSIS' WHERE StepName = 'ExtractAssessments';` | An empty `EduDW_SSIS`, with assessments set to SSIS (DEC-05). |
| 18 | `python -m generator.generate`. In a second PowerShell window: `python -m mock_api.serve --as-of 2025-10-31`. | The API answers on `http://localhost:8000/health`. |
| 19 | Run `Master.dtsx` as a **Full** batch as of 2025-10-31. Stop the API, restart it with `--as-of 2026-06-01`, then run it as an **Incremental** batch as of 2026-06-01. | Both batches `Succeeded` in `etl.BatchRun`, with `Orchestrator = SSIS`. **Screenshots**: control flow, data flow, the successful run. |
| 20 | `python -m validation.checksum --db EduDW --other EduDW_SSIS` | Every table says `same`. The SSIS path built exactly the warehouse the Mac built (the Phase 7 proof, now across machines and orchestrators). **Screenshot.** |
| 21 | Deploy the project to the SSIS catalog (SSISDB), then create a SQL Server Agent job with one step running `Master.dtsx` as an Incremental batch, scheduled nightly. Run it once by hand. | Job history shows success. **Screenshot.** |
| 22 | In SSMS: `SELECT TOP (50) * FROM EduDW_SSIS.etl.PackageEventLog ORDER BY EventID DESC;` | Rows from all four event types. **Screenshot.** |
| 23 | Commit the `.dtsx` files and the project from `ssis\` and push. | They're on GitHub (code moves through GitHub only). |

Definition of done #8 is proved by steps 19–22 and their screenshots.
