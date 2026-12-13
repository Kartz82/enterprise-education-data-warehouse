"""The schema freeze (Phase 8, A-05, DEC-33).

    python -m utilities.schema            compare the deployed EduDW with sql/schema_freeze.json
    python -m utilities.schema --write    rewrite the freeze file (only with an amendment that says why)

The fingerprint covers what the Windows side builds on: every table and column with its type and
nullability, identity columns, primary, unique and foreign keys, check constraints, indexes (keys,
includes, filters), and the names and parameters of views and procs. It ignores the database name,
so any deployed copy can be compared.
"""
from __future__ import annotations

import argparse
import json
import sys

import pyodbc

from utilities.config import REPO_ROOT, load_settings
from utilities.db import connect

FREEZE_FILE = REPO_ROOT / "sql" / "schema_freeze.json"
SCHEMAS = "('raw', 'stg', 'dw', 'etl', 'dq')"

QUERIES = {
    "columns": f"""
        SELECT s.name + '.' + t.name, c.column_id, c.name, ty.name, c.max_length, c.precision, c.scale,
               c.is_nullable, c.is_identity
        FROM sys.tables t JOIN sys.schemas s ON s.schema_id = t.schema_id
        JOIN sys.columns c ON c.object_id = t.object_id
        JOIN sys.types ty ON ty.user_type_id = c.user_type_id
        WHERE s.name IN {SCHEMAS} ORDER BY 1, 2""",
    "indexes": f"""
        SELECT s.name + '.' + t.name, i.name, i.type_desc, i.is_unique, i.is_primary_key, i.is_unique_constraint,
               ISNULL(i.filter_definition, ''),
               (SELECT STRING_AGG(c.name + IIF(ic.is_descending_key = 1, ' DESC', ''), ',') WITHIN GROUP (ORDER BY ic.key_ordinal)
                FROM sys.index_columns ic JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
                WHERE ic.object_id = i.object_id AND ic.index_id = i.index_id AND ic.is_included_column = 0),
               ISNULL((SELECT STRING_AGG(c.name, ',') WITHIN GROUP (ORDER BY c.name)
                FROM sys.index_columns ic JOIN sys.columns c ON c.object_id = ic.object_id AND c.column_id = ic.column_id
                WHERE ic.object_id = i.object_id AND ic.index_id = i.index_id AND ic.is_included_column = 1), '')
        FROM sys.indexes i JOIN sys.tables t ON t.object_id = i.object_id JOIN sys.schemas s ON s.schema_id = t.schema_id
        WHERE s.name IN {SCHEMAS} AND i.type > 0 ORDER BY 1, 2""",
    "foreign_keys": f"""
        SELECT s.name + '.' + t.name, fk.name, rs.name + '.' + rt.name,
               (SELECT STRING_AGG(pc.name + '->' + rc.name, ',') WITHIN GROUP (ORDER BY k.constraint_column_id)
                FROM sys.foreign_key_columns k
                JOIN sys.columns pc ON pc.object_id = k.parent_object_id AND pc.column_id = k.parent_column_id
                JOIN sys.columns rc ON rc.object_id = k.referenced_object_id AND rc.column_id = k.referenced_column_id
                WHERE k.constraint_object_id = fk.object_id)
        FROM sys.foreign_keys fk JOIN sys.tables t ON t.object_id = fk.parent_object_id
        JOIN sys.schemas s ON s.schema_id = t.schema_id
        JOIN sys.tables rt ON rt.object_id = fk.referenced_object_id JOIN sys.schemas rs ON rs.schema_id = rt.schema_id
        WHERE s.name IN {SCHEMAS} ORDER BY 1, 2""",
    "check_constraints": f"""
        SELECT s.name + '.' + t.name, cc.name, cc.definition
        FROM sys.check_constraints cc JOIN sys.tables t ON t.object_id = cc.parent_object_id
        JOIN sys.schemas s ON s.schema_id = t.schema_id
        WHERE s.name IN {SCHEMAS} ORDER BY 1, 2""",
    "modules": f"""
        SELECT s.name + '.' + o.name, o.type_desc,
               ISNULL((SELECT STRING_AGG(p.name + ' ' + ty.name + IIF(p.is_output = 1, ' OUTPUT', ''), ',')
                       WITHIN GROUP (ORDER BY p.parameter_id)
                       FROM sys.parameters p JOIN sys.types ty ON ty.user_type_id = p.user_type_id
                       WHERE p.object_id = o.object_id), '')
        FROM sys.objects o JOIN sys.schemas s ON s.schema_id = o.schema_id
        WHERE s.name IN {SCHEMAS} AND o.type IN ('P', 'V') ORDER BY 1""",
}


def fingerprint(conn: pyodbc.Connection) -> dict[str, list[list]]:
    cur = conn.cursor()
    return {k: [[v if not isinstance(v, bool) else int(v) for v in row] for row in cur.execute(sql).fetchall()]
            for k, sql in QUERIES.items()}


def diff(frozen: dict, current: dict) -> list[str]:
    out = []
    for section in QUERIES:
        a = {json.dumps(r) for r in frozen.get(section, [])}
        b = {json.dumps(r) for r in current.get(section, [])}
        out += [f"{section}: removed {r}" for r in sorted(a - b)] + [f"{section}: added {r}" for r in sorted(b - a)]
    return out


def main() -> int:
    parser = argparse.ArgumentParser(prog="utilities.schema")
    parser.add_argument("--write", action="store_true", help="rewrite sql/schema_freeze.json from the deployed database")
    args = parser.parse_args()
    with connect(load_settings()) as c:
        current = fingerprint(c)
    if args.write:
        FREEZE_FILE.write_text(json.dumps(current, indent=1) + "\n")
        print(f"Wrote {FREEZE_FILE.relative_to(REPO_ROOT)}")
        return 0
    changes = diff(json.loads(FREEZE_FILE.read_text()), current)
    print("\n".join(changes) if changes else "Schema matches the freeze.")
    return 1 if changes else 0


if __name__ == "__main__":
    sys.exit(main())
