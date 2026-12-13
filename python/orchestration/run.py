"""The Python runner (03-etl.md § 2–3, DEC-06).

    python -m orchestration.run full --as-of 2026-06-01
    python -m orchestration.run incremental --as-of 2026-06-01
    python -m orchestration.run resume
    python -m orchestration.run rerun --batch-id 3

Restart state lives in etl.BatchRun and etl.StepRun, not in this process: the order of steps comes
from etl.Step, every attempt is recorded, and `resume` skips what already succeeded. The SSIS master
package on Windows does the same against the same tables.

Fault injection (tests only): EDW_FAIL_AT_STEP=<StepName> makes that step raise after it has written
part of its data and before it commits (04-test-plan.md § 1).
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import pyodbc

from ingestion.api import extract_attendance
from ingestion.feeds import FILE_FEEDS, FaultInjected
from ingestion.files import extract_files
from utilities.config import Settings, load_settings
from utilities.db import connect
from utilities.logging_setup import setup_logging

log = logging.getLogger("edw.runner")
PROC_NAME = re.compile(r"^(stg|dw|etl)\.usp_[A-Za-z]+$")
STEP_FEED = {feed.step: feed for feed in FILE_FEEDS.values()}
RERUN_FROM = 110  # rerun reprocesses from raw: never re-extracts (03-etl.md § 3)


def call(cur: pyodbc.Cursor, sql: str, *params):
    """Run a statement and read every result set, so a pooled connection is never left busy.
    Returns the first row of the first result set, if any."""
    cur.execute(sql, *params)
    first = None
    while True:
        if cur.description and first is None:
            first = cur.fetchone()
            cur.fetchall()
        if not cur.nextset():
            return first


class StepFailed(RuntimeError):
    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


class BatchFailed(RuntimeError):
    def __init__(self, batch_id: int, step: str, message: str):
        super().__init__(f"Batch {batch_id} failed at {step}: {message}")
        self.batch_id, self.step = batch_id, step


@dataclass
class StepResult:
    rows_in: int | None = None
    rows_out: int | None = None
    rejected: int | None = None


class Runner:
    def __init__(self, settings: Settings, api_url: str | None = None, landing: Path | None = None):
        self.settings = settings
        self.api_url = api_url or settings.api_url
        self.landing = landing or settings.landing_dir

    # ------------------------------------------------------------ commands

    def full(self, as_of: date) -> int:
        return self._new_batch("Full", as_of)

    def incremental(self, as_of: date) -> int:
        return self._new_batch("Incremental", as_of)

    def resume(self) -> int:
        with connect(self.settings, autocommit=True) as c:
            row = c.cursor().execute("SELECT TOP (1) BatchID, Status FROM etl.BatchRun ORDER BY BatchID DESC;").fetchone()
            if row is None or row.Status not in ("Failed", "Running"):
                raise RuntimeError("There is no failed batch to resume.")
            call(c.cursor(), "EXEC etl.usp_ReopenBatch @BatchID = ?, @Mode = 'Resume';", row.BatchID)
        log.info("Resuming batch %d", row.BatchID)
        self._run(row.BatchID, resume=True)
        return row.BatchID

    def rerun(self, batch_id: int) -> int:
        with connect(self.settings, autocommit=True) as c:
            call(c.cursor(), "EXEC etl.usp_ReopenBatch @BatchID = ?, @Mode = 'Rerun';", batch_id)
        log.info("Rerunning batch %d from step %d (from raw)", batch_id, RERUN_FROM)
        self._run(batch_id, min_order=RERUN_FROM)
        return batch_id

    # ------------------------------------------------------------ engine

    def _new_batch(self, batch_type: str, as_of: date) -> int:
        with connect(self.settings, autocommit=True) as c:
            cur = c.cursor()
            batch_id = call(cur, "DECLARE @b int; EXEC etl.usp_StartBatch @BatchType = ?, @AsOfDate = ?, "
                                 "@Orchestrator = 'PythonRunner', @BatchID = @b OUTPUT;", batch_type, as_of)[0]
        log.info("Batch %d started: %s as of %s", batch_id, batch_type, as_of)
        self._run(batch_id)
        return batch_id

    def _run(self, batch_id: int, min_order: int = 0, resume: bool = False) -> None:
        with connect(self.settings, autocommit=True) as ctl:
            cur = ctl.cursor()
            as_of = cur.execute("SELECT AsOfDate FROM etl.BatchRun WHERE BatchID = ?;", batch_id).fetchone()[0]
            if isinstance(as_of, str):
                as_of = date.fromisoformat(as_of)
            steps = cur.execute("SELECT StepName, StepOrder, StepType FROM etl.Step WHERE IsEnabled = 1 "
                                "ORDER BY StepOrder;").fetchall()
            done = {r.StepName for r in cur.execute(
                "SELECT DISTINCT StepName FROM etl.StepRun WHERE BatchID = ? AND Status = 'Succeeded';", batch_id).fetchall()}

            for step in steps:
                if step.StepOrder < min_order:
                    continue
                if resume and step.StepName in done:
                    call(cur, "EXEC etl.usp_StartStep @BatchID = ?, @StepName = ?, @Status = 'Skipped';", batch_id, step.StepName)
                    log.info("  %-32s skipped (already succeeded)", step.StepName)
                    continue
                try:
                    self.run_step(cur, batch_id, step.StepName, step.StepType, as_of)
                except StepFailed as exc:  # the attempt is recorded as failed; the batch fails with it
                    cur.execute("EXEC etl.usp_EndBatch @BatchID = ?, @Status = 'Failed', @ErrorMessage = ?;", batch_id, exc.message)
                    raise BatchFailed(batch_id, step.StepName, exc.message) from exc.__cause__
            cur.execute("EXEC etl.usp_EndBatch @BatchID = ?, @Status = 'Succeeded';", batch_id)
        log.info("Batch %d succeeded", batch_id)

    def run_step(self, cur: pyodbc.Cursor, batch_id: int, name: str, step_type: str, as_of: date) -> StepResult:
        """One attempt of one step, recorded in etl.StepRun. Used by the batch loop and by `orchestration.step`
        (the command the SSIS master package calls for the Python steps)."""
        step_run = call(cur, "DECLARE @s int; EXEC etl.usp_StartStep @BatchID = ?, @StepName = ?, "
                             "@StepRunID = @s OUTPUT;", batch_id, name)[0]
        started = time.monotonic()
        try:
            result = self._execute(name, step_type, batch_id, as_of)
        except Exception as exc:
            msg = f"{type(exc).__name__}: {exc}"[:2000]
            cur.execute("EXEC etl.usp_EndStep @StepRunID = ?, @Status = 'Failed', @ErrorMessage = ?;", step_run, msg)
            log.error("  %-32s FAILED: %s", name, msg)
            raise StepFailed(msg) from exc
        cur.execute("EXEC etl.usp_EndStep @StepRunID = ?, @Status = 'Succeeded', @RowsIn = ?, @RowsOut = ?, "
                    "@RowsRejected = ?;", step_run, result.rows_in, result.rows_out, result.rejected)
        log.info("  %-32s ok  in=%s out=%s rejected=%s  %.1fs", name, result.rows_in,
                 result.rows_out, result.rejected, time.monotonic() - started)
        return result

    def _execute(self, name: str, step_type: str, batch_id: int, as_of: date) -> StepResult:
        if step_type == "SSIS":
            raise RuntimeError(f"{name} is an SSIS step on this machine; the Python runner can't run it.")
        if step_type == "Python":
            with connect(self.settings) as conn:
                if name == "ExtractAttendance":
                    s = extract_attendance(conn, batch_id, as_of, self.api_url)
                    return StepResult(s.rows_in, s.rows_out, 0)
                feed = STEP_FEED.get(name)
                if feed is None:
                    raise RuntimeError(f"No Python loader for step {name}.")
                s = extract_files(conn, feed, batch_id, as_of, self.landing)
                return StepResult(s.rows_in, s.rows_out, s.rejected)
        if not PROC_NAME.match(name):
            raise RuntimeError(f"Unexpected proc name in etl.Step: {name!r}")
        inject = os.environ.get("EDW_FAIL_AT_STEP") == name
        with connect(self.settings, autocommit=not inject) as conn:
            cur = conn.cursor()
            row = call(cur, f"EXEC {name} @BatchID = ?;", batch_id)
            if inject:  # the proc's writes are inside this open transaction: fail before commit
                conn.rollback()
                raise FaultInjected(f"Fault injected in {name} (EDW_FAIL_AT_STEP).")
        return StepResult(*(row[:3] if row else (None, None, None)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="orchestration.run", description="EDW batch runner")
    sub = parser.add_subparsers(dest="command", required=True)
    for cmd in ("full", "incremental"):
        p = sub.add_parser(cmd)
        p.add_argument("--as-of", required=True, type=date.fromisoformat)
    sub.add_parser("resume")
    p = sub.add_parser("rerun")
    p.add_argument("--batch-id", required=True, type=int)
    args = parser.parse_args(argv)
    setup_logging()
    runner = Runner(load_settings())
    try:
        if args.command == "full":
            runner.full(args.as_of)
        elif args.command == "incremental":
            runner.incremental(args.as_of)
        elif args.command == "resume":
            runner.resume()
        else:
            runner.rerun(args.batch_id)
    except (BatchFailed, pyodbc.Error, RuntimeError) as exc:
        log.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
