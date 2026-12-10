"""Mac-only smoke test for SQL Server under Rosetta (Phase 1, A-04).

Inserts 100,000 rows into a temp table and reads them back. Under broken emulation the
engine typically crashes or stalls here; a pass means the container is fit to build on.
"""
import pytest

from utilities.config import load_settings
from utilities.db import connect

pytestmark = pytest.mark.mac

ROWS = 100_000


def test_insert_and_read_back_100k_rows():
    settings = load_settings()
    with connect(settings, role="etl") as conn:
        cur = conn.cursor()
        cur.execute("CREATE TABLE #smoke (Id int NOT NULL PRIMARY KEY, Payload char(100) NOT NULL);")
        cur.execute(
            f"""
            WITH n AS (
                SELECT TOP ({ROWS}) ROW_NUMBER() OVER (ORDER BY (SELECT NULL)) AS Id
                FROM sys.all_objects a CROSS JOIN sys.all_objects b
            )
            INSERT INTO #smoke (Id, Payload) SELECT Id, REPLICATE('x', 100) FROM n;
            """
        )
        count, total = cur.execute("SELECT COUNT(*), SUM(CAST(Id AS bigint)) FROM #smoke;").fetchone()
    assert count == ROWS
    assert total == ROWS * (ROWS + 1) // 2
