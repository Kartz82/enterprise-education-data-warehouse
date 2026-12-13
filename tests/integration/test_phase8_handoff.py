"""Phase 8: schema freeze and the backup that moves EduDW to Windows (DEC-33, DEC-34)."""
import json

import pytest

from it_helpers import LAST_DAY, fresh_db, run_batch
from utilities.backup import _state, restore
from utilities.db import connect
from utilities.schema import FREEZE_FILE, diff, fingerprint

pytestmark = pytest.mark.integration


def test_schema_frozen(tmp_path):
    """A fresh deploy matches sql/schema_freeze.json exactly: any schema change has to update the freeze on purpose."""
    settings = fresh_db("Freeze", tmp_path)
    with connect(settings) as c:
        changes = diff(json.loads(FREEZE_FILE.read_text()), fingerprint(c))
    assert changes == []


def test_backup_restore_roundtrip(small_world):
    """A backup restored under another name, the way the Windows checklist does it, is the same warehouse."""
    source = fresh_db("BakSource", small_world["landing"])
    run_batch(source, small_world["store"], "full", LAST_DAY)
    bak = "/var/opt/mssql/data/EduDW_IT_BakSource.bak"
    with connect(source, role="sa", database="master", autocommit=True) as c:
        cur = c.cursor()
        cur.execute(f"BACKUP DATABASE [{source.db_name}] TO DISK = ? WITH COMPRESSION, CHECKSUM, INIT, FORMAT;", bak)
        while cur.nextset():
            pass
    target = fresh_db("BakTarget", small_world["landing"])
    restore(target, bak)
    assert _state(target) == _state(source)


def test_step_command_matches_runner(small_world):
    """Driving a batch one step at a time, the way the SSIS master package will, gives the same warehouse
    as the Python runner (DEC-35)."""
    from it_helpers import runner_as_of
    from orchestration.step import run_one
    from validation.checksum import table_checksums

    reference = fresh_db("StepRef", small_world["landing"])
    run_batch(reference, small_world["store"], "full", LAST_DAY)
    stepwise = fresh_db("StepCli", small_world["landing"])
    with runner_as_of(stepwise, small_world["store"], LAST_DAY) as r, connect(stepwise, autocommit=True) as c:
        cur = c.cursor()
        cur.execute("DECLARE @b int; EXEC etl.usp_StartBatch @BatchType = 'Full', @AsOfDate = ?, "
                    "@Orchestrator = 'SSIS', @BatchID = @b OUTPUT;", LAST_DAY)
        batch = cur.fetchone()[0]
        while cur.nextset():
            pass
        steps = [s[0] for s in cur.execute("SELECT StepName FROM etl.Step ORDER BY StepOrder").fetchall()]
        for step in steps:
            assert run_one(r, batch, step) == 0, step
        cur.execute("EXEC etl.usp_EndBatch @BatchID = ?, @Status = 'Succeeded';", batch)
    with connect(reference) as a, connect(stepwise) as b:
        assert table_checksums(a) == table_checksums(b)
