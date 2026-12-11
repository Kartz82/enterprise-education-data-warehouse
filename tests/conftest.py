"""Shared fixtures. The full generator runs at most once per pytest session per mode."""
from pathlib import Path

import pytest

from generator.generate import DEFAULT_CONFIG, generate


def run_generator(root: Path, clean: bool = False, config: Path = DEFAULT_CONFIG):
    result = generate(config, root / "landing", root / "api", root / "manifest.json", clean=clean)
    return root, result


@pytest.fixture(scope="session")
def dirty(tmp_path_factory):
    """Sources with every planted defect, as `make generate` writes them."""
    return run_generator(tmp_path_factory.mktemp("dirty"))


@pytest.fixture(scope="session")
def clean(tmp_path_factory):
    """The same world with no defects planted."""
    return run_generator(tmp_path_factory.mktemp("clean"), clean=True)
