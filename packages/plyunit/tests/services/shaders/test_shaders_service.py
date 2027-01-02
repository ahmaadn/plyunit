from __future__ import annotations

import gc
import importlib
from itertools import count
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest
from raylib.enums import ShaderUniformDataType

import plyunit.services.shaders.service as shader_mod
from plyunit.core.units.service_unit import ServiceUnit
from plyunit.core.units.unit_registry import UnitRegistry
from plyunit.handler import Shader
from plyunit.services.shaders import Shaders


@pytest.fixture()
def env(monkeypatch: pytest.MonkeyPatch):
    registry = UnitRegistry()
    unit_mod = importlib.import_module("plyunit.core.units.unit")
    monkeypatch.setattr(unit_mod, "units", registry)
    ids = count(2)
    locations = {b"time": 3, b"zero": 0, b"missing": -1}
    fake_rl = SimpleNamespace(
        LoadShader=Mock(
            side_effect=lambda *_: SimpleNamespace(id=next(ids), locs=object())
        ),
        LoadShaderFromMemory=Mock(
            side_effect=lambda *_: SimpleNamespace(id=next(ids), locs=object())
        ),
        UnloadShader=Mock(),
        IsShaderValid=Mock(
            side_effect=lambda raw: raw.id > 0 and raw.locs is not None
        ),
        rlGetShaderIdDefault=Mock(return_value=1),
        GetShaderLocation=Mock(side_effect=lambda raw, name: locations.get(name, 7)),
        SetShaderValue=Mock(),
        ffi=SimpleNamespace(
            NULL=None,
            new=Mock(side_effect=lambda kind, values: (kind, values)),
        ),
    )
    monkeypatch.setattr(
        shader_mod,
        "resolve_asset_uri",
        lambda uri: (uri.removeprefix("vfs://").removeprefix("uid://"), None, None),
    )
    monkeypatch.setattr(
        shader_mod,
        "read_bytes_with_hash",
        lambda uri: (
            uri.encode("utf-8"),
            shader_mod.compute_content_hash(uri.encode("utf-8")),
        ),
    )
    monkeypatch.setattr(shader_mod, "rl", fake_rl)
    service = Shaders()
    yield SimpleNamespace(service=service, rl=fake_rl, registry=registry)
    fake_rl.UnloadShader.side_effect = None
    for item in registry.group(Shaders):
        item.destroy()


@pytest.mark.parametrize("name, location", [("time", 3), ("zero", 0)])
def test_uniform_location_is_cached_including_zero(env, name, location) -> None:
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    raw = handle.raw_shader
    env.service.set_value(handle, name, 1.5, ShaderUniformDataType.SHADER_UNIFORM_FLOAT)
    env.service.set_value(handle, name, 2.0, ShaderUniformDataType.SHADER_UNIFORM_FLOAT)
    assert handle.locations == {name: location}
    env.rl.GetShaderLocation.assert_called_once_with(raw, name.encode("utf-8"))
    assert env.rl.SetShaderValue.call_args_list == [
        call(raw, location, ("float[]", (1.5,)), 0),
        call(raw, location, ("float[]", (2.0,)), 0),
    ]


def test_missing_location_is_cached_and_never_updated(env) -> None:
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    env.service.set_value(
        handle, "missing", 1.5, ShaderUniformDataType.SHADER_UNIFORM_FLOAT
    )
    env.service.set_value(
        handle, "missing", 2.0, ShaderUniformDataType.SHADER_UNIFORM_FLOAT
    )
    assert handle.locations == {"missing": -1}
    env.rl.GetShaderLocation.assert_called_once()
    env.rl.ffi.new.assert_not_called()
    env.rl.SetShaderValue.assert_not_called()


def test_location_caches_are_per_handle(env) -> None:
    first = env.service.load("vfs://v.vs", "vfs://f.fs")
    second = env.service.load_from_memory("v_mem", "f_mem")
    env.service.set_value(first, "time", 1, ShaderUniformDataType.SHADER_UNIFORM_FLOAT)
    env.service.set_value(second, "time", 2, ShaderUniformDataType.SHADER_UNIFORM_FLOAT)
    assert first.locations is not second.locations
    assert env.rl.GetShaderLocation.call_count == 2


def test_unload_is_idempotent_and_does_not_modify_raw_struct(env) -> None:
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    raw = handle.raw_shader
    raw_id, raw_locs = raw.id, raw.locs
    env.service.set_value(handle, "time", 1, ShaderUniformDataType.SHADER_UNIFORM_FLOAT)
    env.rl.GetShaderLocation.reset_mock()
    env.rl.SetShaderValue.reset_mock()

    env.service.unload(handle)
    env.service.unload(handle)
    env.service.unload(None)
    assert handle.raw_shader is None
    assert handle.locations == {}
    assert not handle._valid
    assert raw.id == raw_id
    assert raw.locs is raw_locs
    assert not env.service.is_valid(handle)
    assert not env.service.is_valid(None)
    env.rl.UnloadShader.assert_called_once_with(raw)
    env.service.set_value(handle, "time", 3, ShaderUniformDataType.SHADER_UNIFORM_FLOAT)
    env.rl.GetShaderLocation.assert_not_called()
    env.rl.SetShaderValue.assert_not_called()
    with pytest.raises(ValueError, match="invalid shader handle"):
        env.service.get_shader(handle)


def test_validity_checks_handle_state_and_backend_result(env) -> None:
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    handle._valid = False
    assert not env.service.is_valid(handle)
    handle._valid = True
    env.rl.IsShaderValid.return_value = False
    env.rl.IsShaderValid.side_effect = None
    assert not env.service.is_valid(handle)
    with pytest.raises(ValueError, match="invalid shader handle"):
        env.service.get_shader(handle)


def test_foreign_handles_are_not_valid_updated_or_unloaded(env) -> None:
    owner = Shaders()
    foreign = owner.load("vfs://v.vs", "vfs://f.fs")
    unregistered = Shader.from_raw(SimpleNamespace(id=40, locs=object()))
    for handle in (foreign, unregistered):
        assert not env.service.is_valid(handle)
        env.service.unload(handle)
        env.service.set_value(
            handle, "time", 1, ShaderUniformDataType.SHADER_UNIFORM_FLOAT
        )
        with pytest.raises(ValueError, match="invalid shader handle"):
            env.service.get_shader(handle)
    env.rl.UnloadShader.assert_not_called()
    env.rl.GetShaderLocation.assert_not_called()
    assert owner.is_valid(foreign)


def test_service_strongly_retains_handles_until_teardown(env) -> None:
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    asset_id, raw = handle.asset_id, handle.raw_shader
    del handle
    gc.collect()
    assert env.service.get_by_id(asset_id).raw_shader is raw
    env.service.unload_all()
    assert env.service._registry.slot_count == 0
    env.rl.UnloadShader.assert_called_once_with(raw)


def test_destroy_without_an_app_unloads_every_shader_and_unregisters(env) -> None:
    handles = [
        env.service.load("vfs://v.vs", "vfs://f.fs"),
        env.service.load_from_memory("v_mem", "f_mem"),
    ]
    env.service.destroy()
    assert all(handle.raw_shader is None and not handle._valid for handle in handles)
    assert env.rl.UnloadShader.call_count == 2
    assert not env.registry.contains(env.service)
    env.service.destroy()
    assert env.rl.UnloadShader.call_count == 2


def test_registry_detach_releases_resources_before_forgetting_service(env) -> None:
    app = ServiceUnit(name="TestApp")
    env.registry.activate_app(app)
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    env.registry.unregister(env.service)
    assert handle.raw_shader is None
    assert not handle._valid
    env.rl.UnloadShader.assert_called_once()


def test_unload_error_preserves_handle_and_cache_for_retry(env) -> None:
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    raw = handle.raw_shader
    handle.locations["time"] = 3
    env.rl.UnloadShader.side_effect = RuntimeError("GPU release failed")
    with pytest.raises(RuntimeError, match="GPU release failed"):
        env.service.unload(handle)
    assert env.service.is_valid(handle)
    assert handle.raw_shader is raw
    assert handle.locations == {"time": 3}
    env.rl.UnloadShader.side_effect = None
    env.service.unload(handle)
    assert handle.raw_shader is None
    assert handle.locations == {}


def test_unload_all_attempts_later_handles_after_an_error(env) -> None:
    first = env.service.load("vfs://v1.vs", "vfs://f1.fs")
    second = env.service.load("vfs://v2.vs", "vfs://f2.fs")
    first_raw = first.raw_shader

    def unload(raw):
        if raw is first_raw:
            raise RuntimeError("first shader failed")

    env.rl.UnloadShader.side_effect = unload
    with pytest.raises(ExceptionGroup, match="failed to unload shaders") as caught:
        env.service.unload_all()
    assert len(caught.value.exceptions) == 1
    assert env.service.is_valid(first)
    assert second.raw_shader is None
    assert env.rl.UnloadShader.call_count == 2
    env.rl.UnloadShader.side_effect = None
    env.service.unload_all()
    assert first.raw_shader is None
