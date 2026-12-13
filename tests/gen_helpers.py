"""Helpers shared by the test folders (kept out of conftest.py, which pytest imports specially)."""
from pathlib import Path

from generator.generate import DEFAULT_CONFIG, generate


def run_generator(root: Path, clean: bool = False, config: Path = DEFAULT_CONFIG):
    result = generate(config, root / "landing", root / "api", root / "manifest.json", clean=clean)
    return root, result
