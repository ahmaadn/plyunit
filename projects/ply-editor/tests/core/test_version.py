"""Tests for ply-editor application version metadata."""

from __future__ import annotations

import tomllib
from pathlib import Path

import scripts
from scripts.__version__ import __version__
from scripts.core import limits


def test_version_matches_pyproject() -> None:
    pyproject = Path(__file__).resolve().parents[2] / "pyproject.toml"
    with pyproject.open("rb") as handle:
        expected = tomllib.load(handle)["project"]["version"]

    assert __version__ == expected
    assert limits.APP_VERSION == __version__
    assert scripts.__version__ == __version__
