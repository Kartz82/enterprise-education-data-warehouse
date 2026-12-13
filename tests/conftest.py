"""Shared fixtures. The full generator runs at most once per pytest session per mode."""
import pytest

from gen_helpers import run_generator


@pytest.fixture(scope="session")
def dirty(tmp_path_factory):
    """Sources with every planted defect, as `make generate` writes them."""
    return run_generator(tmp_path_factory.mktemp("dirty"))


@pytest.fixture(scope="session")
def clean(tmp_path_factory):
    """The same world with no defects planted."""
    return run_generator(tmp_path_factory.mktemp("clean"), clean=True)
