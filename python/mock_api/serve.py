"""Run the attendance API: `python -m mock_api.serve --as-of 2026-06-01 [--port 8000]`.

The as_of is required: the API serves only records modified on or before it (DEC-04).
`ApiServer` runs it in a background thread, for `make rebuild` and the integration tests.
"""
from __future__ import annotations

import argparse
import socket
import threading
import time
from pathlib import Path

import uvicorn

from mock_api.app import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_STORE = REPO_ROOT / "datasets" / "api" / "attendance.csv"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ApiServer:
    """`with ApiServer(store, "2025-10-31") as url:` serves the API until the block ends."""

    def __init__(self, store: Path, as_of, port: int | None = None, host: str = "127.0.0.1"):
        self.host, self.port = host, port or free_port()
        config = uvicorn.Config(create_app(store, as_of), host=host, port=self.port, log_level="warning")
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}"

    def __enter__(self) -> str:
        self.thread.start()
        deadline = time.monotonic() + 30
        while not self.server.started:
            if not self.thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError(f"The attendance API didn't start on port {self.port}.")
            time.sleep(0.05)
        return self.url

    def __exit__(self, *exc) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=30)


def main() -> None:
    parser = argparse.ArgumentParser(description="Serve the EDW attendance API.")
    parser.add_argument("--as-of", required=True, help="a date (end of that day) or an ISO datetime")
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    uvicorn.run(create_app(args.store, args.as_of), host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
