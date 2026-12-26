"""Tests for centralized ``plyunit.native`` loader and unified Rust ``plyunit._native``."""

from __future__ import annotations

import importlib
import subprocess
import sys
from typing import Any

import pytest

from plyunit.native import (
    load_batch,
    load_buffer,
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

    assert load_buffer() is native.buffer
    assert load_batch() is native.batch
    assert load_fb() is native.fb
    assert load_particle() is native.particle
    assert load_transform() is native.transform

    for name in ("buffer", "batch", "fb", "particle", "transform"):
        submod: Any = getattr(native, name)
        assert submod.__name__ == f"plyunit._native.{name}"

    assert native.buffer.NativeBuffer.__name__ == "NativeBuffer"
    assert native.fb.NativeFrameBuffer.__name__ == "NativeFrameBuffer"
    assert native.particle.NativeParticlePool.__name__ == "NativeParticlePool"
    assert native.transform.NativeTransformStore.__name__ == "NativeTransformStore"


@pytest.mark.parametrize(
    "loader",
    [load_native, load_buffer, load_batch, load_fb, load_particle, load_transform],
)
def test_native_loaders_fail_fast_when_missing(
    monkeypatch: pytest.MonkeyPatch, loader
) -> None:
    monkeypatch.setitem(sys.modules, "plyunit._native", None)
    with pytest.raises(RuntimeError, match=r"plyunit\._native is required") as exc_info:
        loader()
    assert "no pure-Python fallback" in str(exc_info.value)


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
