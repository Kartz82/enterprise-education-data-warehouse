"""Integration fixtures: each scenario gets its own database on the running SQL Server, so tests never
share state. `loaded` is the real generated year, fully loaded as of the last school day; `small_world`
is the same generator with 120 students, for the restart scenarios that need many fresh loads.
"""
from __future__ import annotations

import os

import pytest
import yaml

from gen_helpers import run_generator
from generator.generate import DEFAULT_CONFIG
from it_helpers import LAST_DAY, fresh_db, run_batch


@pytest.fixture(scope="session")
def loaded(dirty):
    """The real year: one full batch as of the last school day."""
    root, result = dirty
    settings = fresh_db("Full", root / "landing")
    batch = run_batch(settings, root / "api" / "attendance.csv", "full", LAST_DAY)
    return {"settings": settings, "root": root, "manifest": result.manifest, "batch": batch,
            "store": root / "api" / "attendance.csv"}


@pytest.fixture(scope="session")
def small_world(tmp_path_factory):
    root = tmp_path_factory.mktemp("small")
    cfg = yaml.safe_load(DEFAULT_CONFIG.read_text())
    cfg["students"].update(initial=120, new_midyear=25)
    config = root / "small.yaml"
    config.write_text(yaml.safe_dump(cfg))
    _, result = run_generator(root, config=config)
    return {"root": root, "manifest": result.manifest, "store": root / "api" / "attendance.csv",
            "landing": root / "landing"}


@pytest.fixture
def no_fault():
    os.environ.pop("EDW_FAIL_AT_STEP", None)
    yield
    os.environ.pop("EDW_FAIL_AT_STEP", None)
