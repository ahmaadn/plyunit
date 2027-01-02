from __future__ import annotations

import importlib
from pathlib import Path
from types import SimpleNamespace
from typing import get_type_hints
from unittest.mock import Mock

import pytest
from raylib.enums import ShaderUniformDataType

import plyunit.services.shaders.service as shader_mod
from plyunit.core.units.unit_registry import UnitRegistry
from plyunit.handler import Shader
from plyunit.services.shaders import Shaders


@pytest.fixture()
def env(monkeypatch: pytest.MonkeyPatch):
    registry = UnitRegistry()
    unit_mod = importlib.import_module("plyunit.core.units.unit")
    monkeypatch.setattr(unit_mod, "units", registry)
    disk = SimpleNamespace(id=7, locs=object())
    memory = SimpleNamespace(id=8, locs=object())
    fake_rl = SimpleNamespace(
        LoadShader=Mock(return_value=disk),
        LoadShaderFromMemory=Mock(return_value=memory),
        UnloadShader=Mock(),
        IsShaderValid=Mock(side_effect=lambda raw: raw.id > 0),
        rlGetShaderIdDefault=Mock(return_value=1),
        GetShaderLocation=Mock(return_value=3),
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
            uri.removeprefix("vfs://").encode("utf-8"),
            shader_mod.compute_content_hash(uri.removeprefix("vfs://").encode("utf-8")),
        ),
    )
    monkeypatch.setattr(shader_mod, "rl", fake_rl)
    service = Shaders(tags={"custom"})
    yield SimpleNamespace(
        service=service, rl=fake_rl, disk=disk, memory=memory, registry=registry
    )
    fake_rl.UnloadShader.side_effect = None
    service.destroy()


def test_shader_service_constructs_without_loading_backend_resources(env) -> None:
    service = env.service
    assert isinstance(service, Shaders)
    assert service.tags == {"service", "shaders", "custom"}
    assert env.registry.one("@Shaders") is service
    env.rl.LoadShader.assert_not_called()
    env.rl.LoadShaderFromMemory.assert_not_called()
    env.rl.rlGetShaderIdDefault.assert_not_called()


def test_load_uses_concrete_shader_handle_and_uniform_buffer(env) -> None:
    service = env.service
    handle = service.load("vfs://a.vs", "vfs://b.fs")
    assert isinstance(handle, Shader)
    assert handle.raw_shader is env.memory
    assert service.get_shader(handle) is handle
    assert service.is_valid(handle)
    env.rl.LoadShaderFromMemory.assert_called_once_with(b"a.vs", b"b.fs")

    service.set_value(handle, "uTime", 1.5, ShaderUniformDataType.SHADER_UNIFORM_FLOAT)
    env.rl.GetShaderLocation.assert_called_once_with(env.memory, b"uTime")
    env.rl.SetShaderValue.assert_called_once_with(
        env.memory,
        3,
        ("float[]", (1.5,)),
        int(ShaderUniformDataType.SHADER_UNIFORM_FLOAT),
    )

    service.unload(handle)
    assert not service.is_valid(handle)
    assert handle.raw_shader is None
    assert not handle._valid
    assert handle.locations == {}
    env.rl.UnloadShader.assert_called_once_with(env.memory)


def test_load_from_memory_wraps_its_own_shader(env) -> None:
    handle = env.service.load_from_memory("vs", "fs")
    assert isinstance(handle, Shader)
    assert handle.raw_shader is env.memory
    assert env.service.is_valid(handle)
    env.rl.LoadShaderFromMemory.assert_called_once_with(b"vs", b"fs")


@pytest.mark.parametrize("vertex", [None, ""])
def test_omitted_stage_is_passed_as_null_not_empty_filename(env, vertex) -> None:
    env.service.load(vertex, "vfs://sprite.fs")
    env.rl.LoadShaderFromMemory.assert_called_once_with(None, b"sprite.fs")


def test_backend_api_annotations_use_concrete_handles() -> None:
    assert get_type_hints(Shaders.load)["return"] is Shader
    assert get_type_hints(Shaders.load_from_memory)["return"] is Shader
    assert get_type_hints(Shaders.get_shader)["return"] is Shader
    assert get_type_hints(Shaders.set_value)["handle"] is Shader
    assert get_type_hints(Shaders.unload)["handle"] == Shader | None
