# Phase 1 report: environment

Run 2026-12-11 in the cloud build workspace (DEC-21): Ubuntu 24.04, x86-64, Docker 29.10.1, Python 3.13, ODBC Driver 18.
Only real output is quoted below (04-test-plan.md § 1).

## Server

`SERVERPROPERTY` → `16.0.4335.5`, `CU28`, `Developer Edition (64-bit)`.
Image: `mcr.microsoft.com/mssql/server:2022-CU28-GDR1-ubuntu-22.04`.

**Fix made in this phase:** `docker-compose.yml` pinned `2022-CU28-ubuntu-22.04`, which isn't published (`docker compose up` → `not found`).
CU28 exists only with its security update, so the pin is now `2022-CU28-GDR1-ubuntu-22.04`, still one fixed tag (DEC-02).
The Windows install must match CU28 + GDR1 or newer to restore the `.bak`.

## Results

| Command | Expected | Actual |
|---|---|---|
| `make up` | Container healthy | `Container edw-sqlserver  Healthy` (27 s, including the image pull) |
| `make deploy` | `Deployed 3 scripts` | `Deployed 3 scripts` |
| `make deploy` again | Same, no errors (scripts are re-runnable) | `Deployed 3 scripts` |
| `make redeploy` | Drops and recreates `EduDW` | `Dropping database EduDW` … `Deployed 3 scripts` |
| `make test-unit` | 7 passed | `7 passed, 5 deselected` |
| `make test-integration` | 4 passed | `4 passed, 8 deselected` |
| `pytest -m mac` (sanity run, native x86) | 1 passed | `1 passed, 11 deselected` |

The four integration tests: `test_db_connect` (connects as `edw_etl`), `test_schemas_exist` (all five schemas),
`test_etl_login_cannot_change_schema` (`CREATE TABLE` refused for `edw_etl`, DEC-19) and `test_agent_running`
(Agent sessions found: `SQLAgent - Contained AG`, `SQLAgent - Email Logger`, `SQLAgent - Generic Refresher`).

## Still open for Phase 1

The smoke test above ran natively, so it only proves the test itself works. The Rosetta check (A-04) is the owner's
run on the Mac: `documentation/checklists/mac-phase1.md`. Phase 1 is done when that passes.

## What to defend in an interview

1. **Pin the image, and check the pin exists.** A pinned tag makes the Windows restore matchable; the first run caught a tag that was never published.
2. **The pipeline login can't change the schema.** `edw_etl` reads, writes and executes procs; a test proves `CREATE TABLE` fails for it.
3. **Setup scripts are safe to re-run.** Deploying twice, and dropping and redeploying, both finish cleanly.
