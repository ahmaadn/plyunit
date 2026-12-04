"""Tests for centralized ``plyunit.native`` loader and unified ``plyunit._native``."""

from __future__ import annotations

import importlib
import subprocess
import sys
from typing import Any

import pytest

from plyunit.native import (
    load_batch,
    load_fb,
    load_native,
    load_particle,
    load_transform,
)


def test_load_native_and_submodules() -> None:
    native = load_native()
    version = native.version()
    assert isinstance(version, str)
    assert version != ""

    assert load_batch() is native.batch
    assert load_fb() is native.fb
    assert load_particle() is native.particle
    assert load_transform() is native.transform

    batch_mod: Any = native.batch
    fb_mod: Any = native.fb
    particle_mod: Any = native.particle
    transform_mod: Any = native.transform

    assert batch_mod.__name__ == "plyunit._native.batch"
    assert fb_mod.__name__ == "plyunit._native.fb"
    assert particle_mod.__name__ == "plyunit._native.particle"
    assert transform_mod.__name__ == "plyunit._native.transform"

    assert transform_mod.NativeTransformStore.__module__ == "plyunit._native.transform"
    assert transform_mod.TransformArrayView.__module__ == "plyunit._native.transform"


@pytest.mark.parametrize(
    "loader",
    [load_native, load_batch, load_fb, load_particle, load_transform],
)
def test_native_loaders_fail_fast_when_missing(
    monkeypatch: pytest.MonkeyPatch, loader
) -> None:
    monkeypatch.setitem(sys.modules, "plyunit._native", None)
    with pytest.raises(RuntimeError, match=r"plyunit\._native is required") as exc_info:
        loader()
    assert "no NumPy/Python fallback" in str(exc_info.value)


def test_import_plyunit_stays_lazy_without_loading_native() -> None:
    code = """
import sys
import plyunit
assert "plyunit._native" not in sys.modules
assert "plyunit.native" not in sys.modules
"""
    result = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_plyunit_native_meta_package_matches_unified_extension() -> None:
    plyunit_native = importlib.import_module("plyunit_native")
    assert plyunit_native.is_extension_available() is True
    assert plyunit_native.extension_version() == load_native().version()
