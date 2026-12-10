import pytest

from utilities.deploy import FOLDERS, batches, render, script_files


def test_render_substitutes_and_escapes_quotes():
    sql = "CREATE LOGIN x WITH PASSWORD = N'$(ETL_LOGIN_PASSWORD)';"
    assert render(sql, {"ETL_LOGIN_PASSWORD": "a'b"}) == "CREATE LOGIN x WITH PASSWORD = N'a''b';"


def test_render_fails_on_unknown_variable():
    with pytest.raises(KeyError):
        render("SELECT '$(NOPE)';", {})


def test_batches_split_on_go_lines_only():
    sql = "SELECT 1;\nGO\nSELECT 'GOAL';\n  go  \nSELECT 2;"
    assert batches(sql) == ["SELECT 1;", "SELECT 'GOAL';", "SELECT 2;"]


def test_setup_scripts_run_first_in_name_order():
    files = script_files()
    setup = [f for f in files if f.parent.name == "00_setup"]
    assert FOLDERS[0] == "00_setup"
    assert files[: len(setup)] == setup
    assert [f.name for f in setup] == sorted(f.name for f in setup)
