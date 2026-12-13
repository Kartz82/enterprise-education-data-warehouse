# 00 · Architecture overview

Status: **Phase 0, approved 2026-12-10.** Phases 1–8 are built; each phase's report is in `../documentation/reports/`.

This folder holds the Phase 0 design. Each fact lives in one file, and the other files point to it:

| File | Home of |
|---|---|
| `00-overview.md` (this file) | Architecture, stack, Mac/Windows split, repository layout |
| `01-sources.md` | Source specs, school calendar, scale, planted-defect plan |
| `02-data-model.md` | Every table in `raw`, `stg`, `dw`, `etl` and `dq`, star schema, keys, indexes |
| `03-etl.md` | Step order, runner, incremental loads, idempotency, restart, data quality, reconciliation |
| `04-test-plan.md` | Tests, and the phase that proves each Definition-of-done item |
| `../documentation/decisions.md` | Every major decision: the choice, the alternatives, the reason |
| `../documentation/amendments.md` | Changes to the project brief. **They override it.** |

Open decisions for the Phase 0 gate are listed once, in `decisions.md` § Open decisions.

## 1. Architecture

```mermaid
flowchart LR
  subgraph SRC["Simulated sources (Python generator, fixed seed)"]
    S1["Students CSV<br/>daily delta drops"]
    S2["Attendance<br/>FastAPI, paginated"]
    S3["Assessments CSV<br/>per test window"]
    S4["Schools, Teachers,<br/>Courses CSV"]
  end

  subgraph SQL["SQL Server 2022 · database EduDW"]
    RAW["raw<br/>as ingested, all text<br/>+ BatchID, SourceFile, LoadedAt"]
    STG["stg<br/>typed, deduplicated,<br/>standardized"]
    DW["dw<br/>star schema<br/>SCD2 dims + facts"]
    ETL["etl<br/>batches, steps, watermarks,<br/>file manifest, reconciliation"]
    DQ["dq<br/>rules, results,<br/>quarantine"]
  end

  S1 & S3 & S4 -->|"Python loaders<br/>(file manifest + SHA-256)"| RAW
  S2 -->|"Python loader<br/>(watermark)"| RAW
  RAW -->|"T-SQL procs stg.usp_Load*"| STG
  RAW -. "failed rules" .-> DQ
  STG -->|"T-SQL procs dw.usp_Load*"| DW
  RUN["Runner<br/>Mac: Python CLI<br/>Windows: SSIS master package"] --> ETL
  RUN -.-> RAW & STG & DW
  DW --> PBI["Power BI<br/>(Project 3, separate brief)"]
  ETL & DQ --> PBI
```

The runner owns the order of steps and the restart logic. On the Mac it is a Python CLI. On Windows, the SSIS master package calls the same steps and uses the same `etl` tables (decision DEC-06 in `decisions.md`).

## 2. Stack

| Layer | Tool | Version |
|---|---|---|
| Database | SQL Server, Developer edition | 2022, container image pinned to one CU tag in `docker-compose.yml` (DEC-02) |
| Database engine host (Mac) | Docker Desktop with Rosetta, OrbStack as the fallback | Current release (Phase 1 checks it on macOS 26) |
| Editor (Mac) | VS Code + MSSQL extension | Current |
| Generator, mock API, loaders, runner, tests | Python | 3.11+ with pandas, Faker, pyodbc, FastAPI, uvicorn, pytest, PyYAML, requests, python-dotenv |
| Python ↔ SQL Server | Microsoft ODBC Driver 18 | 18.x |
| Orchestration (Windows) | SSIS: Visual Studio 2022 or 2026 Community + SQL Server Integration Services Projects 2022+ | Extension 2.2 or later |
| Scheduling (Windows) | SQL Server Agent | Comes with SQL Server Developer |
| Admin (Windows) | SSMS | Current |
| Version control | Git + GitHub | — |
| Thin command wrapper | `make` | Ships with macOS developer tools |

Every tool is free. Nothing here needs a paid plan.

## 3. Who does what, and where

| Step | Tool | Runs on |
|---|---|---|
| Generate synthetic sources and the defect manifest | Python | Mac |
| Serve attendance API | FastAPI (local) | Mac; Windows for Phase 9 runs |
| Extract and load to `raw`: students, schools, teachers, courses, attendance | Python | Mac and Windows (SSIS calls the same scripts) |
| Extract and load to `raw`: assessments | Python on the Mac. **SSIS Data Flow on Windows**, writing the same `raw.Assessment` contract (DEC-05) | Both |
| `raw` → `stg`, DQ rules, quarantine | T-SQL procs | Both |
| `stg` → `dw`, SCD2, late-key resolution, reconciliation | T-SQL procs | Both |
| Orchestration and restart | Python runner (Mac); SSIS master package with event-handler logging (Windows) | Both, same `etl` tables |
| Nightly schedule | SQL Server Agent | Windows |

This table is the target setup. Phases 1–7 are built and tested in the cloud workspace, with two checks on the Mac (DEC-21).

Work split: about 70% Mac and 30% Windows, per the brief. Code moves through GitHub only. The database moves as a `.bak` through Google Drive. `.dtsx` files are committed back from Windows.

## 4. Repository layout

The brief's layout (brief §6), with two additions recorded in `amendments.md` (A-08):

```
enterprise-education-data-warehouse/
├── architecture/        Phase 0 design (this folder) + Mermaid sources, rendered images in Phase 10
├── datasets/            generator_config.yaml, defect manifest (generated data is git-ignored)
├── python/
│   ├── generator/       synthetic sources + defect manifest
│   ├── mock_api/        attendance FastAPI
│   ├── ingestion/       loaders to raw (file manifest, watermarks)
│   ├── orchestration/   runner: batches, steps, resume              ← added (A-08)
│   ├── validation/      compares dq results with the defect manifest
│   └── utilities/       db connection, logging, config from .env
├── sql/
│   ├── 00_setup/        database, schemas, logins, unknown members, deploy script
│   ├── raw/  staging/  warehouse/  etl/  dq/     table DDL per schema
│   └── procedures/      all usp_ procs, one file each
├── ssis/                .dtsx packages + project file (Phase 9)
├── powerbi/             Project 3
├── tests/               pytest unit + integration, SQL assertion scripts
├── documentation/       data dictionary, runbook, decisions, amendments, Windows checklists
├── Makefile             one-command entry points                    ← added (A-08)
├── docker-compose.yml
├── .env.example
└── README.md
```

## 5. What to defend in an interview

1. **Why five schemas, not three.** `raw` keeps an untouched copy for replay and audit. `etl` and `dq` make every run observable: who loaded what, when, how many rows, and what was rejected and why.
2. **Why the logic sits in T-SQL procs and orchestration sits outside the database.** The procs are the same on the Mac and on Windows. Only the caller changes (Python runner or SSIS), so the transformation logic is tested once.
3. **Why a Python runner and SSIS share the same `etl` tables.** Restart is a property of the data (which steps succeeded), not of the tool. Either orchestrator can resume a batch the other started.
4. **Why everything runs in a container on the Mac.** SQL Server has no macOS build. The container is x86-64 under Rosetta, which Microsoft doesn't support, so Phase 1 tests it first and has a fallback.
