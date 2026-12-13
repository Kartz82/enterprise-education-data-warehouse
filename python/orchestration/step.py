"""Run one step of an existing batch: the command the SSIS master package calls (03-etl.md § 7, DEC-35).

    python -m orchestration.step --batch-id 7 --step ExtractStudents

The attempt is recorded in etl.StepRun exactly as the Python runner records it, and the exit code is
0 on success, 1 on failure. The batch itself (start, end, resume) stays with the caller: SSIS calls
etl.usp_StartBatch, asks etl.usp_StepSucceeded before each step, and calls etl.usp_EndBatch.
"""
from __future__ import annotations

import argparse
import sys
from datetime import date

from orchestration.run import Runner, StepFailed, call
from utilities.config import load_settings
from utilities.db import connect
from utilities.logging_setup import setup_logging


def run_one(runner: Runner, batch_id: int, step: str) -> int:
    with connect(runner.settings, autocommit=True) as c:
        cur = c.cursor()
        row = call(cur, "SELECT b.AsOfDate, b.Status, s.StepType FROM etl.BatchRun b CROSS JOIN etl.Step s "
                        "WHERE b.BatchID = ? AND s.StepName = ?;", batch_id, step)
        if row is None:
            raise SystemExit(f"Batch {batch_id} or step {step} doesn't exist.")
        as_of, status, step_type = row
        if status != "Running":
            raise SystemExit(f"Batch {batch_id} is {status}; a step can only run inside a Running batch.")
        try:
            runner.run_step(cur, batch_id, step, step_type, as_of if isinstance(as_of, date) else date.fromisoformat(as_of))
        except StepFailed:
            return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="orchestration.step")
    parser.add_argument("--batch-id", required=True, type=int)
    parser.add_argument("--step", required=True)
    parser.add_argument("--api-url", default=None, help="default: EDW_API_URL")
    args = parser.parse_args(argv)
    setup_logging()
    return run_one(Runner(load_settings(), api_url=args.api_url), args.batch_id, args.step)


if __name__ == "__main__":
    sys.exit(main())
