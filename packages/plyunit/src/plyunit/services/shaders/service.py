"""Raylib shader service with vfs:// loading, dedup, and uniform handle metadata."""

from __future__ import annotations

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
from plyunit.utils.io import read_bytes_with_hash, resolve_asset_uri
from plyunit.utils.resource_store import ResourceStore
from plyunit.utils.text import bstr
from plyunit.utils.vfs_uri import compute_content_hash, default_asset_id_from_path

if TYPE_CHECKING:
    from plyunit.core.app import App

__all__ = ("Shaders",)


def _to_uniform_buffer(
    value: UniformValue, uniform_type: ShaderUniformDataType
) -> object:
    """Build a correctly sized CFFI buffer for one validated numeric uniform."""
    values = uniform_components(value, uniform_type)
    return rl.ffi.new(uniform_storage_type(uniform_type), values)


def _derive_shader_asset_id(
    vs_path: str | None,
    fs_path: str | None,
) -> str:
    vs_id = default_asset_id_from_path(vs_path) if vs_path else None
    fs_id = default_asset_id_from_path(fs_path) if fs_path else None
    if vs_id and fs_id:
        if vs_id == fs_id:
            return vs_id
        fs_leaf = fs_id.replace("/", "_")
        return f"{vs_id}__{fs_leaf}"
    return vs_id or fs_id or "default"


class Shaders(ServiceUnit):
    """Load shader handles via ``vfs://``/``uid://`` with deduplication and refcounting.

    Handles carry ``asset_id``, optional ``uid``, ``generation``, and ``is_valid``.
    The built-in raylib default shader is always borrowed and never unloaded.
    """

    def __init__(self, tags: set[str] | None = None) -> None:
        """Initialize the shader service without requiring a graphics context."""
        super().__init__(name="Shaders", tags={"service", "shaders"} | (tags or set()))
        self._registry: ResourceStore[rl.Shader, Shader] = ResourceStore("shader")
        self._borrowed: dict[int, Shader] = {}

    def _dispose_raw(self, raw: rl.Shader) -> None:
        default_id = rl.rlGetShaderIdDefault()
        if default_id > 0 and raw.id == default_id:
            return
        rl.UnloadShader(raw)

    def _compile_shader(
        self, vs_code: str | None, fs_code: str | None, *, source: str
    ) -> tuple[rl.Shader, bool]:
        vs = bstr(vs_code) if vs_code else rl.ffi.NULL
        fs = bstr(fs_code) if fs_code else rl.ffi.NULL
        # raylib CFFI accepts ffi.NULL for nullable C strings despite bytes stubs.
        raw = rl.LoadShaderFromMemory(vs, fs)  # pyrefly: ignore [bad-argument-type]
        stages_requested = bool(vs_code or fs_code)
        default_id = rl.rlGetShaderIdDefault()
        borrowed = default_id > 0 and raw is not None and raw.id == default_id
        if raw is None or raw.id <= 0 or not rl.IsShaderValid(raw):
            if raw is not None and not borrowed:
                rl.UnloadShader(raw)
            raise RuntimeError(f"failed to load shader from {source}")
        if borrowed and stages_requested:
            raise RuntimeError(
                f"failed to load shader from {source}; "
                "raylib returned its default shader"
            )
        return raw, borrowed

    def load(
        self,
        vs_uri: str | None = None,
        fs_uri: str | None = None,
        *,
        asset_id: str | None = None,
        replace: bool = False,
    ) -> Shader:
        """Load shader stages from ``vfs://`` or ``uid://`` URIs with dedup."""
        if not vs_uri and not fs_uri:
            return self.load_from_memory(None, None, asset_id=asset_id, replace=replace)

        vs_path: str | None = None
        fs_path: str | None = None
        vs_uid: str | None = None
        fs_uid: str | None = None
        vs_bytes: bytes | None = None
        fs_bytes: bytes | None = None
        vs_hash = "none"
        fs_hash = "none"

        if vs_uri:
            vs_path, _, vs_uid = resolve_asset_uri(vs_uri)
            vs_bytes, vs_hash = read_bytes_with_hash(vs_uri)
        if fs_uri:
            fs_path, _, fs_uid = resolve_asset_uri(fs_uri)
            fs_bytes, fs_hash = read_bytes_with_hash(fs_uri)

        vs_code = vs_bytes.decode("utf-8") if vs_bytes is not None else None
        fs_code = fs_bytes.decode("utf-8") if fs_bytes is not None else None
        del vs_bytes, fs_bytes
        resolved_id = asset_id or _derive_shader_asset_id(vs_path, fs_path)
        uid = vs_uid if vs_uid == fs_uid else (fs_uid or vs_uid)
        dedup_key = (f"hash:{vs_hash}:{fs_hash}", ())
        source = f"({vs_uri or 'default'}, {fs_uri or 'default'})"

        return self._registry.register(
            resolved_id,
            dedup_key=dedup_key,
            uid=uid,
            primary_path=fs_path or vs_path,
            factory=lambda: self._compile_shader(vs_code, fs_code, source=source)[0],
            make_handle=lambda aid, h_uid, gen, raw: Shader.from_raw(
                raw, asset_id=aid, uid=h_uid, generation=gen
            ),
            dispose=self._dispose_raw,
            replace=replace,
        )

    def load_from_memory(
        self,
        vs_code: str | None = None,
        fs_code: str | None = None,
        *,
        asset_id: str | None = None,
        replace: bool = False,
    ) -> Shader:
        """Load shader source strings, deduplicating identical sources."""
        if not vs_code and not fs_code:
            raw, _ = self._compile_shader(None, None, source="default shader")
            handle = Shader.from_raw(raw, asset_id=asset_id or "default")
            self._borrowed[id(handle)] = handle
            return handle

        vs_hash = compute_content_hash(vs_code.encode("utf-8")) if vs_code else "none"
        fs_hash = compute_content_hash(fs_code.encode("utf-8")) if fs_code else "none"
        resolved_id = asset_id or f"memory/{vs_hash[:8]}_{fs_hash[:8]}"
        dedup_key = (f"hash:{vs_hash}:{fs_hash}", ())
        return self._registry.register(
            resolved_id,
            dedup_key=dedup_key,
            uid=None,
            factory=lambda: self._compile_shader(
                vs_code, fs_code, source="in-memory source"
            )[0],
            make_handle=lambda aid, h_uid, gen, raw: Shader.from_raw(
                raw, asset_id=aid, uid=h_uid, generation=gen
            ),
            dispose=self._dispose_raw,
            replace=replace,
        )

    def get_by_id(self, asset_id: str) -> Shader:
        """Return the registered shader handle for ``asset_id``."""
        return self._registry.get(asset_id)

    def unload(self, handle: Shader | None) -> None:
        """Release a tracked shader handle (refcounted for shared programs)."""
        if handle is None:
            return
        borrowed = self._borrowed.get(id(handle))
        if borrowed is handle:
            handle.raw_shader = None
            handle._valid = False
            handle.locations.clear()
            del self._borrowed[id(handle)]
            return
        if not self.is_valid(handle):
            return
        self._registry.unregister(handle.asset_id, dispose=self._dispose_raw)
        handle.raw_shader = None
        handle._valid = False
        handle.locations.clear()

    def unload_all(self) -> None:
        """Attempt every tracked unload, retaining failures for retry."""
        errors: list[Exception] = []
        for handle in list(self._registry.aliases.values()):
            try:
                self._registry.unregister(handle.asset_id, dispose=self._dispose_raw)
                handle.raw_shader = None
                handle._valid = False
                handle.locations.clear()
            except Exception as exc:
                errors.append(exc)
        for handle in list(self._borrowed.values()):
            handle.raw_shader = None
            handle._valid = False
            handle.locations.clear()
        self._borrowed.clear()
        if errors:
            raise ExceptionGroup("failed to unload shaders", errors)

    def is_valid(self, handle: Shader | None) -> bool:
        """Return whether this service owns a live, usable shader handle."""
        if handle is None:
            return False
        raw = handle.raw_shader
        if not handle._valid or raw is None or raw.id <= 0:
            return False
        if self._borrowed.get(id(handle)) is handle:
            return bool(rl.IsShaderValid(raw))
        if not handle.asset_id:
            return False
        current = self._registry.get_or_none(handle.asset_id)
        if current is not handle:
            return False
        if not self._registry.is_handle_live(handle.asset_id, handle.generation):
            return False
        return bool(rl.IsShaderValid(raw))

    def get_shader(self, handle: Shader) -> Shader:
        """Return the same validated handle, raising ``ValueError`` if invalid."""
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
        """Set one named scalar or vector uniform using a numeric value."""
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

    def _location(self, handle: Shader, name: str) -> int:
        """Resolve uniform locations once per handle, including zero and misses."""
        cached = handle.locations.get(name)
        if cached is not None:
            return cached
        raw = handle.raw_shader
        if raw is None:
            return -1
        loc = rl.GetShaderLocation(raw, bstr(name))
        handle.locations[name] = loc
        return loc

    def on_detach(self, app: App) -> None:
        """Release shaders before the owning app closes its graphics context."""
        self.unload_all()

    def destroy(self) -> None:
        """Release shaders even if this service was never attached to an app."""
        self.unload_all()
        super().destroy()
