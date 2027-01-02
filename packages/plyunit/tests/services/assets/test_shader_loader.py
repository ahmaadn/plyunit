from __future__ import annotations

import importlib
from array import array
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from raylib.enums import ShaderUniformDataType

import plyunit.services.shaders.service as shader_mod
from plyunit.core.units.unit_registry import UnitRegistry
from plyunit.handler import Shader
from plyunit.services.shaders import Shaders
from plyunit.services.shaders._uniform import uniform_components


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
        IsShaderValid=Mock(
            side_effect=lambda raw: raw.id > 0 and raw.locs is not None
        ),
        rlGetShaderIdDefault=Mock(return_value=1),
        GetShaderLocation=Mock(return_value=3),
        SetShaderValue=Mock(),
        ffi=SimpleNamespace(
            NULL=None,
            new=Mock(side_effect=lambda kind, values: (kind, tuple(values))),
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
    service = Shaders()
    yield SimpleNamespace(service=service, rl=fake_rl, disk=disk, memory=memory)
    fake_rl.UnloadShader.side_effect = None
    service.destroy()


def test_shader_service_delegates_loading_and_uniforms_to_raylib(env) -> None:
    disk = env.service.load("vfs://sprite.vs", "vfs://sprite.fs")
    memory = env.service.load_from_memory("vs-code", "fs-code")
    assert disk.raw_shader is env.memory
    assert memory.raw_shader is env.memory
    env.rl.LoadShaderFromMemory.assert_any_call(b"sprite.vs", b"sprite.fs")
    env.rl.LoadShaderFromMemory.assert_any_call(b"vs-code", b"fs-code")
    env.service.set_value(
        disk, "u_time", 1.5, ShaderUniformDataType.SHADER_UNIFORM_FLOAT
    )
    env.rl.GetShaderLocation.assert_called_once_with(env.memory, b"u_time")
    env.rl.SetShaderValue.assert_called_once_with(env.memory, 3, ("float[]", (1.5,)), 0)
    env.service.unload(disk)
    env.rl.UnloadShader.assert_called_once_with(env.memory)


@pytest.mark.parametrize("loader", ["load", "load_from_memory"])
def test_default_shader_is_borrowed_and_its_struct_is_never_modified(
    env, loader
) -> None:
    default = SimpleNamespace(id=1, locs=object())
    env.rl.LoadShaderFromMemory.return_value = default
    handle = getattr(env.service, loader)()
    assert env.service.is_valid(handle)
    handle.locations["time"] = 3
    locs = default.locs
    env.service.unload(handle)
    assert handle.raw_shader is None
    assert not handle._valid
    assert handle.locations == {}
    assert default.id == 1
    assert default.locs is locs
    env.rl.UnloadShader.assert_not_called()


@pytest.mark.parametrize("loader", ["load", "load_from_memory"])
def test_compile_failure_returning_default_does_not_own_or_unload_it(
    env, loader
) -> None:
    default = SimpleNamespace(id=1, locs=object())
    env.rl.LoadShaderFromMemory.return_value = default
    with pytest.raises(RuntimeError, match="raylib returned its default shader"):
        getattr(env.service, loader)(
            "vfs://bad.vs" if loader == "load" else "bad-vs",
            "vfs://bad.fs" if loader == "load" else "bad-fs",
        )
    assert env.service._registry.slot_count == 0
    env.rl.UnloadShader.assert_not_called()
    assert default.id == 1
    assert default.locs is not None


@pytest.mark.parametrize("raw", [None, SimpleNamespace(id=0, locs=None)])
def test_invalid_load_results_are_rejected_and_partial_resources_released(
    env, raw
) -> None:
    env.rl.LoadShaderFromMemory.return_value = raw
    with pytest.raises(RuntimeError, match="failed to load shader"):
        env.service.load("vfs://v.vs", "vfs://f.fs")
    assert env.service._registry.slot_count == 0
    if raw is None:
        env.rl.UnloadShader.assert_not_called()
    else:
        env.rl.UnloadShader.assert_called_once_with(raw)


def test_zero_id_shader_is_released_when_no_default_program_exists(env) -> None:
    partial = SimpleNamespace(id=0, locs=object())
    env.rl.LoadShaderFromMemory.return_value = partial
    env.rl.rlGetShaderIdDefault.return_value = 0
    with pytest.raises(RuntimeError, match="failed to load shader"):
        env.service.load("v", "f")
    env.rl.UnloadShader.assert_called_once_with(partial)
    assert env.service._registry.slot_count == 0


def test_handle_creation_failure_releases_owned_shader(env, monkeypatch) -> None:
    monkeypatch.setattr(
        Shader, "from_raw", Mock(side_effect=RuntimeError("wrap failed"))
    )
    with pytest.raises(RuntimeError, match="wrap failed"):
        env.service.load("v", "f")
    env.rl.UnloadShader.assert_called_once_with(env.memory)
    assert env.service._registry.slot_count == 0


@pytest.mark.parametrize(
    "kind, value, storage, expected",
    [
        (ShaderUniformDataType.SHADER_UNIFORM_FLOAT, 1.5, "float[]", (1.5,)),
        (ShaderUniformDataType.SHADER_UNIFORM_VEC2, [1, 2], "float[]", (1.0, 2.0)),
        (
            ShaderUniformDataType.SHADER_UNIFORM_VEC3,
            (1, 2, 3),
            "float[]",
            (1.0, 2.0, 3.0),
        ),
        (
            ShaderUniformDataType.SHADER_UNIFORM_VEC4,
            (1, 0.5, 0.25, 1),
            "float[]",
            (1.0, 0.5, 0.25, 1.0),
        ),
        (ShaderUniformDataType.SHADER_UNIFORM_INT, 7, "int[]", (7,)),
        (ShaderUniformDataType.SHADER_UNIFORM_IVEC2, [1, 2], "int[]", (1, 2)),
        (ShaderUniformDataType.SHADER_UNIFORM_IVEC3, (1, 2, 3), "int[]", (1, 2, 3)),
        (
            ShaderUniformDataType.SHADER_UNIFORM_IVEC4,
            (1, 2, 3, 4),
            "int[]",
            (1, 2, 3, 4),
        ),
        (ShaderUniformDataType.SHADER_UNIFORM_UINT, 7, "unsigned int[]", (7,)),
        (
            ShaderUniformDataType.SHADER_UNIFORM_UIVEC2,
            [1, 2],
            "unsigned int[]",
            (1, 2),
        ),
        (
            ShaderUniformDataType.SHADER_UNIFORM_UIVEC3,
            (1, 2, 3),
            "unsigned int[]",
            (1, 2, 3),
        ),
        (
            ShaderUniformDataType.SHADER_UNIFORM_UIVEC4,
            (1, 2, 3, 4),
            "unsigned int[]",
            (1, 2, 3, 4),
        ),
        (ShaderUniformDataType.SHADER_UNIFORM_SAMPLER2D, 4, "int[]", (4,)),
    ],
)
def test_uniform_values_are_converted_to_correctly_sized_buffers(
    env, kind, value, storage, expected
) -> None:
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    env.service.set_value(handle, "value", value, int(kind))
    env.rl.ffi.new.assert_called_once_with(storage, expected)
    env.rl.SetShaderValue.assert_called_once_with(
        env.memory, 3, (storage, expected), int(kind)
    )


def test_general_numeric_sequence_is_supported(env) -> None:
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    env.service.set_value(
        handle,
        "value",
        array("f", [1, 2, 3]),
        ShaderUniformDataType.SHADER_UNIFORM_VEC3,
    )
    env.rl.SetShaderValue.assert_called_once_with(
        env.memory, 3, ("float[]", (1.0, 2.0, 3.0)), 2
    )


@pytest.mark.parametrize("value", [1, (), [1], [1, 2], [1, 2, 3, 4]])
def test_wrong_component_count_is_rejected_before_backend_update(env, value) -> None:
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    with pytest.raises(ValueError, match="exactly 3 component"):
        env.service.set_value(
            handle, "value", value, ShaderUniformDataType.SHADER_UNIFORM_VEC3
        )
    env.rl.ffi.new.assert_not_called()
    env.rl.SetShaderValue.assert_not_called()


@pytest.mark.parametrize("value", [object(), "1", b"1", [object()]])
def test_raw_pointers_and_nonnumeric_values_are_not_part_of_the_service_port(
    env, value
) -> None:
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    with pytest.raises(TypeError, match="numeric"):
        env.service.set_value(
            handle, "value", value, ShaderUniformDataType.SHADER_UNIFORM_FLOAT
        )
    env.rl.ffi.new.assert_not_called()
    env.rl.SetShaderValue.assert_not_called()


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf"), 1e100])
def test_nonfinite_or_overflowing_float_uniforms_are_rejected(env, value) -> None:
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    with pytest.raises(ValueError, match="finite 32-bit"):
        env.service.set_value(
            handle, "value", value, ShaderUniformDataType.SHADER_UNIFORM_FLOAT
        )
    env.rl.SetShaderValue.assert_not_called()


@pytest.mark.parametrize(
    "value", [1.5, float("inf"), float("nan"), 2**31, -(2**31) - 1]
)
def test_fractional_or_out_of_range_integer_uniforms_are_rejected(env, value) -> None:
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    with pytest.raises(ValueError):
        env.service.set_value(
            handle, "value", value, ShaderUniformDataType.SHADER_UNIFORM_INT
        )
    env.rl.SetShaderValue.assert_not_called()


def test_signed_int_boundaries_and_integral_floats_are_supported() -> None:
    assert uniform_components(
        -(2**31), ShaderUniformDataType.SHADER_UNIFORM_INT
    ) == (-(2**31),)
    assert uniform_components(
        2**31 - 1, ShaderUniformDataType.SHADER_UNIFORM_INT
    ) == (2**31 - 1,)
    assert uniform_components(2.0, ShaderUniformDataType.SHADER_UNIFORM_INT) == (2,)


def test_unsigned_int_boundaries_and_range_validation(env) -> None:
    assert uniform_components(0, ShaderUniformDataType.SHADER_UNIFORM_UINT) == (0,)
    assert uniform_components(
        2**32 - 1, ShaderUniformDataType.SHADER_UNIFORM_UINT
    ) == (2**32 - 1,)
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    for bad in (-1, 2**32):
        with pytest.raises(ValueError, match="unsigned 32-bit"):
            env.service.set_value(
                handle, "value", bad, ShaderUniformDataType.SHADER_UNIFORM_UINT
            )
    env.rl.SetShaderValue.assert_not_called()


def test_huge_integer_cannot_overflow_float_uniform_storage(env) -> None:
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    with pytest.raises(ValueError, match="finite 32-bit"):
        env.service.set_value(
            handle, "value", 10**1000, ShaderUniformDataType.SHADER_UNIFORM_FLOAT
        )
    env.rl.SetShaderValue.assert_not_called()


@pytest.mark.parametrize("bad_type", [100, True, False, "float"])
def test_invalid_uniform_enum_raises_without_backend_update(env, bad_type) -> None:
    handle = env.service.load("vfs://v.vs", "vfs://f.fs")
    with pytest.raises(ValueError):
        env.service.set_value(handle, "value", 1.0, bad_type)
    env.rl.ffi.new.assert_not_called()
    env.rl.SetShaderValue.assert_not_called()
