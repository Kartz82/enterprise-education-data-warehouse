"""Helpers for the integration tests: fresh databases, an API per as_of, batches, SQL assertion scripts."""
from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import date
from pathlib import Path

from mock_api.serve import ApiServer
from orchestration.run import Runner
from utilities.config import load_settings
from utilities.db import connect
from utilities.deploy import deploy

LAST_DAY = date(2026, 6, 1)
SQL_DIR = Path(__file__).resolve().parents[1] / "sql"


def fresh_db(name: str, landing: Path):
    """A dropped-and-redeployed database named EduDW_IT_<name>, with settings pointing at it."""
    settings = replace(load_settings(), db_name=f"EduDW_IT_{name}", landing_dir=landing)
    deploy(settings, drop=True)
    return settings


@contextmanager
def runner_as_of(settings, store: Path, as_of):
    with ApiServer(store, as_of) as url:
        yield Runner(settings, api_url=url)


def run_batch(settings, store: Path, kind: str, as_of: date) -> int:
    with runner_as_of(settings, store, as_of) as r:
        return getattr(r, kind)(as_of)


def sql_check(settings, script: str) -> list:
    """Run a tests/sql assertion script; it returns rows only when the check fails."""
    with connect(settings) as c:
        return c.cursor().execute((SQL_DIR / script).read_text()).fetchall()
