import pytest

from utilities.config import ConfigError, load_settings


@pytest.fixture
def env(monkeypatch, tmp_path):
    for name in ["MSSQL_SA_PASSWORD", "ETL_LOGIN_PASSWORD", "EDW_DB_NAME", "EDW_DB_PORT"]:
        monkeypatch.delenv(name, raising=False)
    missing = tmp_path / "no.env"  # an empty path, so a developer's real .env can't leak into tests
    return monkeypatch, missing


def test_missing_password_is_an_error(env):
    monkeypatch, missing = env
    monkeypatch.setenv("ETL_LOGIN_PASSWORD", "x")
    with pytest.raises(ConfigError, match="MSSQL_SA_PASSWORD"):
        load_settings(missing)


def test_db_name_must_be_identifier(env):
    monkeypatch, missing = env
    monkeypatch.setenv("MSSQL_SA_PASSWORD", "x")
    monkeypatch.setenv("ETL_LOGIN_PASSWORD", "y")
    monkeypatch.setenv("EDW_DB_NAME", "Edu];DROP")
    with pytest.raises(ConfigError, match="EDW_DB_NAME"):
        load_settings(missing)


def test_defaults(env):
    monkeypatch, missing = env
    monkeypatch.setenv("MSSQL_SA_PASSWORD", "x")
    monkeypatch.setenv("ETL_LOGIN_PASSWORD", "y")
    s = load_settings(missing)
    assert (s.db_host, s.db_port, s.db_name) == ("localhost", 1433, "EduDW")
