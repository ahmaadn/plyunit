"""Raylib shader service with handle-based resource ownership."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

import raylib as rl
from raylib.enums import ShaderUniformDataType

from plyunit.core.types import UniformValue
from plyunit.core.units.service_unit import ServiceUnit
from plyunit.handler import Shader
from plyunit.services.shaders._uniform import (
    coerce_uniform_type,
    uniform_components,
    uniform_storage_type,
)
from plyunit.utils.text import bstr

if TYPE_CHECKING:
    from plyunit.core.app import App

__all__ = ("Shaders",)


def _to_uniform_buffer(
    value: UniformValue, uniform_type: ShaderUniformDataType
) -> object:
    """Build a correctly sized CFFI buffer for one validated numeric uniform."""
    values = uniform_components(value, uniform_type)
    return rl.ffi.new(uniform_storage_type(uniform_type), values)


class Shaders(ServiceUnit):
    """Load shader handles and update named uniforms through raylib.

    Handles are strongly retained until explicit unload or service teardown.
    This service alone owns its loaded programs; other services' handles are
    never unloaded or updated. The built-in shader is always borrowed.
    """

    def __init__(self, tags: set[str] | None = None) -> None:
        """Initialize the shader service without requiring a graphics context.

        Args:
            tags: Extra tags added to the service unit.
        """
        super().__init__(name="Shaders", tags={"service", "shaders"} | (tags or set()))
        self._handles: dict[int, Shader] = {}
        self._owned: set[int] = set()

    def load(
        self, vs_path: str | Path | None = None, fs_path: str | Path | None = None
    ) -> Shader:
        """Load shader files, omitting empty or absent stages.

        Args:
            vs_path: Vertex shader path, or ``None`` to use the default stage.
            fs_path: Fragment shader path, or ``None`` to use the default stage.

        Returns:
            A tracked shader handle. With both stages absent, the default
            shader is borrowed rather than owned.

        Raises:
            RuntimeError: If loading fails, including raylib's default fallback
                after a requested shader fails to compile.
        """
        vs = bstr(str(vs_path)) if vs_path else rl.ffi.NULL
        fs = bstr(str(fs_path)) if fs_path else rl.ffi.NULL
        # raylib CFFI accepts ffi.NULL for nullable C strings despite bytes stubs.
        raw = rl.LoadShader(vs, fs)  # pyrefly: ignore [bad-argument-type]
        return self._register(
            raw,
            stages_requested=bool(vs_path or fs_path),
            source=(
                f"files {str(vs_path) if vs_path else None!r}, "
                f"{str(fs_path) if fs_path else None!r}"
            ),
        )

    def load_from_memory(
        self, vs_code: str | None = None, fs_code: str | None = None
    ) -> Shader:
        """Load source strings, omitting empty or absent stages.

        Args:
            vs_code: Vertex source, or ``None`` to use the default stage.
            fs_code: Fragment source, or ``None`` to use the default stage.

        Returns:
            A tracked owned shader, or a borrowed default if both stages are
            absent.

        Raises:
            RuntimeError: If compilation fails or no valid shader is returned.
        """
        vs = bstr(vs_code) if vs_code else rl.ffi.NULL
        fs = bstr(fs_code) if fs_code else rl.ffi.NULL
        # raylib CFFI accepts ffi.NULL for nullable C strings despite bytes stubs.
        raw = rl.LoadShaderFromMemory(vs, fs)  # pyrefly: ignore [bad-argument-type]
        return self._register(
            raw,
            stages_requested=bool(vs_code or fs_code),
            source="in-memory source",
        )

    def unload(self, handle: Shader | None) -> None:
        """Release a tracked shader and invalidate only its owning handle.

        Args:
            handle: Handle created by this service. ``None``, foreign handles,
                and previously released handles are ignored.

        An unload error leaves the handle tracked for a later retry. Borrowed
        default programs and their shared location arrays are never freed.
        """
        if handle is None or self._handles.get(id(handle)) is not handle:
            return
        raw = handle.raw_shader
        if raw is not None and id(handle) in self._owned:
            rl.UnloadShader(raw)
        handle.raw_shader = None
        handle._valid = False
        handle.locations.clear()
        del self._handles[id(handle)]
        self._owned.discard(id(handle))

    def unload_all(self) -> None:
        """Attempt every tracked unload, retaining failures for retry.

        Raises:
            ExceptionGroup: If one or more backend unloads fail.
        """
        errors: list[Exception] = []
        for handle in list(self._handles.values()):
            try:
                self.unload(handle)
            except Exception as exc:
                errors.append(exc)
        if errors:
            raise ExceptionGroup("failed to unload shaders", errors)

    def is_valid(self, handle: Shader | None) -> bool:
        """Return whether this service owns a live, usable shader handle."""
        if handle is None or self._handles.get(id(handle)) is not handle:
            return False
        raw = handle.raw_shader
        return bool(
            handle._valid and raw is not None and raw.id > 0 and rl.IsShaderValid(raw)
        )

    def get_shader(self, handle: Shader) -> Shader:
        """Return the same validated handle, never a raw backend shader.

        Args:
            handle: Shader handle owned by this service.

        Returns:
            The input handle, suitable for core rendering APIs.

        Raises:
            ValueError: If the handle is released, foreign, or invalid.
        """
        if not self.is_valid(handle):
            raise ValueError("invalid shader handle")
        return handle

    def set_value(
        self,
        handle: Shader,
        name: str,
        value: UniformValue,
        uniform_type: ShaderUniformDataType | int,
    ) -> None:
        """Set one named scalar or vector uniform using a numeric value.

        Args:
            handle: Shader handle owned by this service; invalid handles are
                ignored.
            name: Uniform name; unknown names are ignored and cached.
            value: Scalar or numeric sequence with exactly the required number
                of components. Raw backend pointers are not accepted.
            uniform_type: Raylib ``ShaderUniformDataType`` enum or its integer
                constant.

        Raises:
            TypeError: If values are not numeric.
            ValueError: If the type, component count, range, or precision is
                invalid.
        """
        if not self.is_valid(handle):
            return
        loc = self._location(handle, name)
        if loc < 0:
            return
        uniform = coerce_uniform_type(uniform_type)
        buffer = _to_uniform_buffer(value, uniform)
        raw = handle.raw_shader
        if raw is not None:
            rl.SetShaderValue(raw, loc, buffer, int(uniform))

    def _register(
        self, raw: rl.Shader | None, *, stages_requested: bool, source: str
    ) -> Shader:
        """Validate a load result and track only resources this service may own."""
        default_id = int(rl.rlGetShaderIdDefault())
        borrowed = default_id > 0 and raw is not None and int(raw.id) == default_id
        if raw is None or raw.id <= 0 or not rl.IsShaderValid(raw):
            if raw is not None and not borrowed:
                rl.UnloadShader(raw)
            raise RuntimeError(f"failed to load shader from {source}")
        if borrowed and stages_requested:
            raise RuntimeError(
                f"failed to load shader from {source}; "
                "raylib returned its default shader"
            )
        try:
            handle = Shader.from_raw(raw)
        except BaseException:
            if not borrowed:
                rl.UnloadShader(raw)
            raise
        self._handles[id(handle)] = handle
        if not borrowed:
            self._owned.add(id(handle))
        return handle

    def _location(self, handle: Shader, name: str) -> int:
        """Resolve uniform locations once per handle, including zero and misses."""
        cached = handle.locations.get(name)
        if cached is not None:
            return cached
        raw = handle.raw_shader
        if raw is None:
            return -1
        loc = int(rl.GetShaderLocation(raw, bstr(name)))
        handle.locations[name] = loc
        return loc

    def on_detach(self, app: App) -> None:
        """Release shaders before the owning app closes its graphics context."""
        self.unload_all()

    def destroy(self) -> None:
        """Release shaders even if this service was never attached to an app."""
        self.unload_all()
        super().destroy()
