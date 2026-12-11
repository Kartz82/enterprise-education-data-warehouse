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

## Mac check under Rosetta (A-04), 2026-12-11

The smoke test above ran natively, so it only proved the test itself works. The Rosetta check was run on the owner's
MacBook Air (Apple Silicon), Docker Desktop 29.10.1, using `documentation/checklists/mac-phase1.md` at commit `a0ea230`.
Rosetta was confirmed from inside an amd64 container (`/run/rosetta/rosetta` handler enabled).

| Command | Expected | Actual |
|---|---|---|
| `make up` | Container healthy | `Container edw-sqlserver  Healthy` (image `2022-CU28-GDR1-ubuntu-22.04`) |
| `make deploy` | `Deployed 3 scripts` | `Deployed 3 scripts` |
| `make smoke` | 1 passed | `test_insert_and_read_back_100k_rows PASSED`, `1 passed, 11 deselected in 0.61s` |
| `make test-integration` | 4 passed | `4 passed, 8 deselected in 0.21s` |

The container had 0 restarts and no out-of-memory kills during the run. The fallback (OrbStack) isn't needed.

That run used a `.venv` on Python 3.10.9, below the 3.11+ in `00-overview.md` § 2. The `.venv` was rebuilt on
pyenv's Python 3.12.0 and the suite re-run against the same container: `make deploy` → `Deployed 3 scripts`,
`make test-unit` → `7 passed`, `make test-integration` → `4 passed`, `make smoke` → `1 passed, 11 deselected in 0.24s`.

**Phase 1 is done.**

## What to defend in an interview

1. **Pin the image, and check the pin exists.** A pinned tag makes the Windows restore matchable; the first run caught a tag that was never published.
2. **The pipeline login can't change the schema.** `edw_etl` reads, writes and executes procs; a test proves `CREATE TABLE` fails for it.
3. **Setup scripts are safe to re-run.** Deploying twice, and dropping and redeploying, both finish cleanly.
