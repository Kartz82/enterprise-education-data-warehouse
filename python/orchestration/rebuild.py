"""`make rebuild` (Definition of done #1, 03-etl.md § 2): drop and redeploy EduDW, generate the sources,
serve the attendance API, run a full batch as of the last school day, then print the proof:
row counts, reconciliation, and the quarantine compared with the defect manifest.

    python -m orchestration.rebuild [--as-of 2026-06-01]

`make rebuild` starts the container first. The API runs inside this process on a free port and stops
when the batch ends.
"""
from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import date

from generator.generate import DEFAULT_API_DIR, DEFAULT_MANIFEST, generate
from mock_api.serve import ApiServer
from orchestration.run import BatchFailed, Runner
from utilities.config import load_settings
from utilities.db import connect
from utilities.deploy import deploy
from utilities.logging_setup import setup_logging
from validation.manifest_check import compare

log = logging.getLogger("edw.rebuild")
TABLES = ["dw.DimSchool", "dw.DimTeacher", "dw.DimCourse", "dw.DimStudent",
          "dw.FactEnrollment", "dw.FactAttendance", "dw.FactAssessment"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="orchestration.rebuild")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date(2026, 6, 1))
    args = parser.parse_args(argv)
    setup_logging()
    started = time.monotonic()
    settings = load_settings()

    log.info("1/4 Redeploying %s from scratch", settings.db_name)
    deploy(settings, drop=True)
    log.info("2/4 Generating the sources")
    generate(landing=settings.landing_dir)
    log.info("3/4 Full batch as of %s", args.as_of)
    store = DEFAULT_API_DIR / "attendance.csv"
    try:
        with ApiServer(store, args.as_of) as url:
            batch = Runner(settings, api_url=url).full(args.as_of)
    except BatchFailed as exc:
        log.error("%s", exc)
        return 1

    log.info("4/4 Checking the result")
    with connect(settings) as c:
        cur = c.cursor()
        for t in TABLES:
            log.info("  %-20s %9s rows", t, f"{cur.execute(f'SELECT COUNT(*) FROM {t} WHERE 1 = 1').fetchone()[0]:,}")
        recon = cur.execute("SELECT Entity, Status FROM etl.RowCountReconciliation WHERE BatchID = ? ORDER BY Entity",
                            batch).fetchall()
        log.info("  Reconciliation: %s", ", ".join(f"{e} {s}" for e, s in recon))
        result = compare(c, DEFAULT_MANIFEST, store)
    mismatches = sum(sum(result[k].values()) for k in ("missing_files", "extra_files", "missing_attendance", "extra_attendance"))
    log.info("  Defect manifest: %d planted rows expected in quarantine, %d found, %d mismatches",
             result["expected"], result["found"], mismatches)
    ok = mismatches == 0 and all(s == "Pass" for _, s in recon)
    log.info("Rebuild %s in %.0f s (batch %d)", "succeeded" if ok else "FAILED", time.monotonic() - started, batch)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
