"""SQL Server connections through Microsoft ODBC Driver 18."""
from __future__ import annotations

from contextlib import contextmanager
from typing import Iterator, Literal

import pyodbc

from utilities.config import Settings

# Pooling off: a pooled connection can come back with the previous user's autocommit-off session state
# (implicit transactions on), so a later proc's COMMIT would only lower @@TRANCOUNT and never commit.
pyodbc.pooling = False

Role = Literal["etl", "sa"]
DRIVER = "ODBC Driver 18 for SQL Server"


def connection_string(settings: Settings, role: Role = "etl", database: str | None = None) -> str:
    """Build a connection string. 'sa' is for setup only; the pipeline uses 'etl' (DEC-19)."""
    user, password = ("sa", settings.sa_password) if role == "sa" else ("edw_etl", settings.etl_password)
    db = database if database is not None else settings.db_name
    # TrustServerCertificate: the local container uses a self-signed certificate.
    # Encryption stays on (Driver 18's default); only the certificate check is relaxed, and only locally.
    return (
        f"DRIVER={{{DRIVER}}};SERVER={settings.db_host},{settings.db_port};DATABASE={db};"
        f"UID={user};PWD={{{password.replace('}', '}}')}}};Encrypt=yes;TrustServerCertificate=yes;"
    )


@contextmanager
def connect(settings: Settings, role: Role = "etl", database: str | None = None,
            autocommit: bool = False) -> Iterator[pyodbc.Connection]:
    conn = pyodbc.connect(connection_string(settings, role, database), autocommit=autocommit, timeout=15)
    try:
        yield conn
    finally:
        conn.close()
