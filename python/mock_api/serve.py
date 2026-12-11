"""Run the attendance API: `python -m mock_api.serve --as-of 2026-06-01 [--port 8000]`.

The as_of is required: the API serves only records modified on or before it (DEC-04).
"""
from __future__ import annotations

import argparse
from pathlib import Path

import uvicorn

from mock_api.app import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the EDW attendance API.")
    parser.add_argument("--as-of", required=True, help="a date (end of that day) or an ISO datetime")
    parser.add_argument("--store", type=Path, default=REPO_ROOT / "datasets" / "api" / "attendance.csv")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run(create_app(args.store, args.as_of), host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
