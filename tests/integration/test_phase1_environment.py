"""Phase 1 checks against a running, deployed SQL Server (04-test-plan.md § 2)."""
import pytest

from utilities.config import load_settings
from utilities.db import connect

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def settings():
    return load_settings()


def test_db_connect(settings):
    with connect(settings, role="etl") as conn:
        user, db = conn.cursor().execute("SELECT SUSER_SNAME(), DB_NAME();").fetchone()
    assert (user, db) == ("edw_etl", settings.db_name)


def test_schemas_exist(settings):
    with connect(settings, role="etl") as conn:
        rows = conn.cursor().execute(
            "SELECT name FROM sys.schemas WHERE name IN ('raw','stg','dw','etl','dq');"
        ).fetchall()
    assert sorted(r.name for r in rows) == ["dq", "dw", "etl", "raw", "stg"]


def test_etl_login_cannot_change_schema(settings):
    with connect(settings, role="etl") as conn:
        with pytest.raises(Exception, match="permission"):
            conn.cursor().execute("CREATE TABLE etl.ShouldFail (Id int);")


def test_agent_running(settings):
    # SQL Server Agent on Linux shows up as its own session; this works on Linux and Windows alike.
    with connect(settings, role="sa", database="master") as conn:
        n = conn.cursor().execute(
            "SELECT COUNT(*) FROM sys.dm_exec_sessions WHERE program_name LIKE N'SQLAgent%';"
        ).fetchone()[0]
    assert n > 0
