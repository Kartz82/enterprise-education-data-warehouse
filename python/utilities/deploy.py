"""Deploy the SQL scripts in order: `python -m utilities.deploy [--drop]`.

Runs every .sql file under sql/00_setup, then the schema folders and procedures, in name order.
Scripts use sqlcmd-style $(VAR) placeholders and GO batch separators, so the same files also
run unchanged in SSMS (SQLCMD mode) on the Windows machine.
"""
from __future__ import annotations

import argparse
import logging
import re
from pathlib import Path

from utilities.config import REPO_ROOT, Settings, load_settings
from utilities.dimdate import seed_dim_date
from utilities.db import connect
from utilities.logging_setup import setup_logging

log = logging.getLogger("edw.deploy")

SQL_ROOT = REPO_ROOT / "sql"
# Order matters: setup first, then tables by schema, then procs that reference those tables.
FOLDERS = ["00_setup", "etl", "dq", "raw", "staging", "warehouse", "procedures"]
_GO = re.compile(r"^\s*GO\s*;?\s*$", re.IGNORECASE | re.MULTILINE)
_VAR = re.compile(r"\$\((\w+)\)")


def _literal(value: str) -> str:
    """Escape for use inside an N'...' literal, so a quote in a password can't break the script."""
    return value.replace("'", "''")


def render(sql: str, variables: dict[str, str]) -> str:
    def sub(match: re.Match[str]) -> str:
        name = match.group(1)
        if name not in variables:
            raise KeyError(f"Script uses $({name}) but no value is defined for it.")
        return _literal(variables[name])
    return _VAR.sub(sub, sql)


def batches(sql: str) -> list[str]:
    return [b.strip() for b in _GO.split(sql) if b.strip()]


def script_files() -> list[Path]:
    files: list[Path] = []
    for folder in FOLDERS:
        files.extend(sorted((SQL_ROOT / folder).glob("*.sql")))
    return files


def deploy(settings: Settings, drop: bool = False) -> int:
    variables = {"EDW_DB_NAME": settings.db_name, "ETL_LOGIN_PASSWORD": settings.etl_password}
    with connect(settings, role="sa", database="master", autocommit=True) as conn:
        cur = conn.cursor()
        if drop:
            log.warning("Dropping database %s", settings.db_name)
            cur.execute(
                f"IF DB_ID(N'{settings.db_name}') IS NOT NULL "
                f"BEGIN ALTER DATABASE [{settings.db_name}] SET SINGLE_USER WITH ROLLBACK IMMEDIATE; "
                f"DROP DATABASE [{settings.db_name}]; END;"
            )
        count = 0
        for path in script_files():
            log.info("Running %s", path.relative_to(REPO_ROOT))
            for batch in batches(render(path.read_text(encoding="utf-8"), variables)):
                cur.execute(batch)
                while cur.nextset():  # drain every result set so errors in later statements surface
                    pass
            count += 1
        cur.execute(f"USE [{settings.db_name}];")
        log.info("Filled dw.DimDate with %d dates", seed_dim_date(cur))
    log.info("Deployed %d scripts", count)
    return count


def main() -> None:
    parser = argparse.ArgumentParser(description="Deploy EDW SQL scripts.")
    parser.add_argument("--drop", action="store_true", help="drop and recreate the database first")
    args = parser.parse_args()
    setup_logging()
    deploy(load_settings(), drop=args.drop)


if __name__ == "__main__":
    main()
