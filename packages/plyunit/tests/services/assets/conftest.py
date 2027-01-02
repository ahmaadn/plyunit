"""Isolated service registry and native-call fixtures for asset regression tests."""

from __future__ import annotations

import importlib

import pytest

from asset_fakes import FakeGPU, FakeImages
from plyunit.core.units.unit_registry import UnitRegistry
from plyunit.services.assets import Assets


@pytest.fixture(autouse=True)
def isolated_registry(monkeypatch: pytest.MonkeyPatch) -> UnitRegistry:
    registry = UnitRegistry()
    module = importlib.import_module("plyunit.core.units.unit")
    monkeypatch.setattr(module, "units", registry)
    return registry


@pytest.fixture
def gpu(monkeypatch: pytest.MonkeyPatch) -> FakeGPU:
    gpu = FakeGPU()
    module = importlib.import_module("plyunit.services.assets.service")
    monkeypatch.setattr(module, "rl", gpu.native_module())
    return gpu


@pytest.fixture
def images(monkeypatch: pytest.MonkeyPatch) -> FakeImages:
    fake = FakeImages()
    module = importlib.import_module("plyunit.handler")
    monkeypatch.setattr(module, "rl", fake.native_module())
    return fake


@pytest.fixture
def manager(tmp_path, gpu: FakeGPU, images: FakeImages) -> Assets:
    from plyunit.utils.io import reset_io_state, set_asset_root

    set_asset_root(tmp_path)
    mgr = Assets()
    yield mgr
    reset_io_state()
