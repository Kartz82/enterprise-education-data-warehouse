"""The `.bak` that moves EduDW to the Windows machine (Phase 8), and its proof.

    python -m utilities.backup create     Mac: back up EduDW, copy it out of the container, write the proof file
    python -m utilities.backup restore --bak <path the server can read>
                                          Windows: restore it into the default data folder, map the edw_etl login
    python -m utilities.backup verify     Windows, after the restore: check the restored copy against the proof

`create` writes datasets/backup/EduDW.bak and datasets/backup/EduDW.bak.json. The JSON holds the
file's SHA-256, the server build it came from, the row count of every table, the warehouse checksums
(validation.checksum) and the schema fingerprint. `verify` recomputes all of them on the restored
database and fails on any difference, so "it restored" means "it's the same warehouse".
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import pyodbc

from utilities.config import REPO_ROOT, Settings, load_settings
from utilities.db import connect
from utilities.schema import FREEZE_FILE, diff, fingerprint
from validation.checksum import table_checksums

BACKUP_DIR = REPO_ROOT / "datasets" / "backup"
CONTAINER = "edw-sqlserver"


def _drain(cur: pyodbc.Cursor) -> None:
    while cur.nextset():
        pass


def table_counts(conn: pyodbc.Connection) -> dict[str, int]:
    cur = conn.cursor()
    tables = [r[0] for r in cur.execute(
        "SELECT QUOTENAME(s.name) + '.' + QUOTENAME(t.name) FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id "
        "WHERE s.name IN ('raw','stg','dw','etl','dq') ORDER BY 1").fetchall()]
    return {t: cur.execute(f"SELECT COUNT_BIG(*) FROM {t}").fetchone()[0] for t in tables}


def _state(settings: Settings) -> dict:
    with connect(settings) as c:
        cur = c.cursor()
        batches = [list(map(str, r)) for r in cur.execute(
            "SELECT BatchID, BatchType, AsOfDate, Status FROM etl.BatchRun ORDER BY BatchID").fetchall()]
        return {"tables": table_counts(c),
                "dw_checksums": {k: v[0] for k, v in table_checksums(c).items()},
                "schema": fingerprint(c), "batches": batches}


def create(settings: Settings, container: str = CONTAINER) -> Path:
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    name = settings.db_name
    inside = f"/var/opt/mssql/data/{name}.bak"
    with connect(settings, role="sa", database="master", autocommit=True) as c:
        cur = c.cursor()
        cur.execute(f"BACKUP DATABASE [{name}] TO DISK = ? WITH COMPRESSION, CHECKSUM, INIT, FORMAT, "
                    f"NAME = N'{name} full backup';", inside)
        _drain(cur)
        cur.execute("RESTORE VERIFYONLY FROM DISK = ? WITH CHECKSUM;", inside)
        _drain(cur)
        files = [[r.LogicalName, r.Type] for r in cur.execute("RESTORE FILELISTONLY FROM DISK = ?;", inside).fetchall()]
        version = cur.execute("SELECT CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(40)), "
                              "CAST(SERVERPROPERTY('ProductUpdateLevel') AS nvarchar(20))").fetchone()
    out = BACKUP_DIR / f"{name}.bak"
    subprocess.run(["docker", "cp", f"{container}:{inside}", str(out)], check=True)
    proof = {
        "database": name,
        "file": out.name,
        "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
        "bytes": out.stat().st_size,
        "server_version": version[0], "update_level": version[1],
        "logical_files": files,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **_state(settings),
    }
    out.with_suffix(".bak.json").write_text(json.dumps(proof, indent=1) + "\n")
    return out


def restore(settings: Settings, bak: str) -> None:
    """Restore as sa into the instance's default data and log folders, then map the edw_etl user to a login
    on this server (logins live in master, so they don't travel inside a .bak)."""
    name = settings.db_name
    with connect(settings, role="sa", database="master", autocommit=True) as c:
        cur = c.cursor()
        data_dir, log_dir = cur.execute("SELECT CAST(SERVERPROPERTY('InstanceDefaultDataPath') AS nvarchar(260)), "
                                        "CAST(SERVERPROPERTY('InstanceDefaultLogPath') AS nvarchar(260))").fetchone()
        files = cur.execute("RESTORE FILELISTONLY FROM DISK = ?;", bak).fetchall()
        _drain(cur)
        moves, params = [], []
        for f in files:
            folder = data_dir if f.Type == "D" else log_dir
            suffix = ".mdf" if f.Type == "D" else "_log.ldf"
            moves.append("MOVE ? TO ?")
            params += [f.LogicalName, f"{folder}{name}{suffix}"]
        cur.execute(f"RESTORE DATABASE [{name}] FROM DISK = ? WITH {', '.join(moves)}, CHECKSUM, RECOVERY, REPLACE;",
                    bak, *params)
        _drain(cur)
        cur.execute("IF SUSER_ID(N'edw_etl') IS NULL EXEC (N'CREATE LOGIN edw_etl WITH PASSWORD = ' "
                    "+ ? + N', CHECK_POLICY = ON');", "N'" + settings.etl_password.replace("'", "''") + "'")
        _drain(cur)
        cur.execute(f"USE [{name}]; ALTER USER edw_etl WITH LOGIN = edw_etl;")
        _drain(cur)


def verify(settings: Settings, proof_path: Path) -> list[str]:
    proof = json.loads(proof_path.read_text())
    problems = []
    with connect(settings) as c:
        have = c.cursor().execute("SELECT CAST(SERVERPROPERTY('ProductVersion') AS nvarchar(40))").fetchone()[0]
    if tuple(map(int, have.split("."))) < tuple(map(int, proof["server_version"].split("."))):
        problems.append(f"Server build {have} is older than the backup's {proof['server_version']}.")
    now = _state(settings)
    for t, n in proof["tables"].items():
        if now["tables"].get(t) != n:
            problems.append(f"{t}: {now['tables'].get(t)} rows, expected {n}")
    for t, h in proof["dw_checksums"].items():
        if now["dw_checksums"].get(t) != h:
            problems.append(f"{t}: checksum differs")
    problems += diff(proof["schema"], now["schema"])
    problems += [f"freeze: {d}" for d in diff(json.loads(FREEZE_FILE.read_text()), now["schema"])]
    if now["batches"] != proof["batches"]:
        problems.append("etl.BatchRun differs")
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(prog="utilities.backup")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("create")
    r = sub.add_parser("restore")
    r.add_argument("--bak", required=True, help="the .bak's path as the SQL Server service sees it")
    v = sub.add_parser("verify")
    v.add_argument("--proof", type=Path, default=None, help="default: datasets/backup/<db>.bak.json")
    args = parser.parse_args()
    settings = load_settings()
    if args.command == "create":
        out = create(settings)
        proof = json.loads(out.with_suffix(".bak.json").read_text())
        print(f"Wrote {out.relative_to(REPO_ROOT)} ({proof['bytes']:,} bytes, sha256 {proof['sha256'][:16]}…) "
              f"from SQL Server {proof['server_version']} {proof['update_level']}")
        print(f"Proof: {out.with_suffix('.bak.json').relative_to(REPO_ROOT)}")
        return 0
    if args.command == "restore":
        restore(settings, args.bak)
        print(f"Restored {settings.db_name} from {args.bak} and mapped edw_etl.")
        return 0
    problems = verify(settings, args.proof or BACKUP_DIR / f"{settings.db_name}.bak.json")
    print("\n".join(problems) if problems else "Restored database matches the backup proof: row counts, "
          "warehouse checksums, schema freeze and batches.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
