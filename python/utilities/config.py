"""Settings for every EDW component, read from the environment (and .env if present).

Nothing here has a default password: a missing secret is an error, never a silent fallback.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

REPO_ROOT = Path(__file__).resolve().parents[2]
_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


class ConfigError(RuntimeError):
    """A required setting is missing or malformed."""


@dataclass(frozen=True)
class Settings:
    db_host: str
    db_port: int
    db_name: str
    sa_password: str
    etl_password: str
    api_url: str
    landing_dir: Path


def _required(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise ConfigError(f"{name} is not set. Copy .env.example to .env and fill it in.")
    return value


def load_settings(env_file: Path | None = None) -> Settings:
    """Load settings; values already in the environment win over .env."""
    load_dotenv(env_file or REPO_ROOT / ".env", override=False)

    db_name = os.environ.get("EDW_DB_NAME", "EduDW")
    if not _IDENTIFIER.match(db_name):
        # The name is placed inside [brackets] in setup scripts, so only plain identifiers are allowed.
        raise ConfigError(f"EDW_DB_NAME must be a plain identifier, got {db_name!r}.")

    landing = Path(os.environ.get("EDW_LANDING_DIR", "./datasets/landing"))
    if not landing.is_absolute():
        landing = REPO_ROOT / landing

    return Settings(
        db_host=os.environ.get("EDW_DB_HOST", "localhost"),
        db_port=int(os.environ.get("EDW_DB_PORT", "1433")),
        db_name=db_name,
        sa_password=_required("MSSQL_SA_PASSWORD"),
        etl_password=_required("ETL_LOGIN_PASSWORD"),
        api_url=os.environ.get("EDW_API_URL", "http://localhost:8000"),
        landing_dir=landing,
    )
