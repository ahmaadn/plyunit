"""Centralized fail-fast loader and typed re-exports for ``plyunit._native``."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from plyunit._native import (
        NativeArrayView as NativeArrayView,
        NativeBatchModule as NativeBatchModule,
        NativeBuffer as NativeBuffer,
        NativeBufferModule as NativeBufferModule,
        NativeFrameBuffer as NativeFrameBuffer,
        NativeFrameBufferModule as NativeFrameBufferModule,
        NativeImGuiGL3 as NativeImGuiGL3,
        NativeImGuiModule as NativeImGuiModule,
        NativeMeshGeometry as NativeMeshGeometry,
        NativeMeshModule as NativeMeshModule,
        NativeModule as NativeModule,
        NativeParticleModule as NativeParticleModule,
        NativeParticlePool as NativeParticlePool,
        NativePhysicsModule as NativePhysicsModule,
        NativePhysicsWorld as NativePhysicsWorld,
        NativeTransformModule as NativeTransformModule,
        NativeTransformStore as NativeTransformStore,
    )
else:

    class _GenericPlaceholder:
        def __class_getitem__(cls, _item: Any) -> Any:
            return Any

    NativeArrayView = _GenericPlaceholder
    NativeBatchModule = Any
    NativeBuffer = Any
    NativeBufferModule = Any
    NativeFrameBuffer = Any
    NativeFrameBufferModule = Any
    NativeImGuiGL3 = Any
    NativeImGuiModule = Any
    NativeMeshGeometry = Any
    NativeMeshModule = Any
    NativeModule = Any
    NativeParticleModule = Any
    NativeParticlePool = Any
    NativePhysicsModule = Any
    NativePhysicsWorld = Any
    NativeTransformModule = Any
    NativeTransformStore = Any

__all__ = (
    "NativeArrayView",
    "NativeBatchModule",
    "NativeBuffer",
    "NativeBufferModule",
    "NativeFrameBuffer",
    "NativeFrameBufferModule",
    "NativeImGuiGL3",
    "NativeImGuiModule",
    "NativeMeshGeometry",
    "NativeMeshModule",
    "NativeModule",
    "NativeParticleModule",
    "NativeParticlePool",
    "NativePhysicsModule",
    "NativePhysicsWorld",
    "NativeTransformModule",
    "NativeTransformStore",
    "has_imgui",
    "has_mesh",
    "has_physics",
    "load_batch",
    "load_buffer",
    "load_fb",
    "load_imgui",
    "load_mesh",
    "load_native",
    "load_particle",
    "load_physics",
    "load_transform",
)


def load_native() -> NativeModule:
    """Import ``plyunit._native`` or fail fast without a pure-Python fallback."""
    try:
        module = importlib.import_module("plyunit._native")
    except Exception as exc:
        raise RuntimeError(
            "Rust extension plyunit._native is required (no pure-Python fallback). "
            "Build it inside WSL Debian:\n"
            "  sudo apt update && sudo apt install -y lld clang   # one-time\n"
            "  ./scripts/build_native_wsl.sh\n"
            "See also: ./verify.sh in the repository root."
        ) from exc
    return cast("NativeModule", module)


def load_buffer() -> NativeBufferModule:
    """Return the native buffer submodule from ``plyunit._native``."""
    return load_native().buffer


def load_batch() -> NativeBatchModule:
    """Return the native UBR batch submodule from ``plyunit._native``."""
    return load_native().batch


def load_fb() -> NativeFrameBufferModule:
    """Return the native FrameBuffer submodule from ``plyunit._native``."""
    return load_native().fb


def has_mesh() -> bool:
    """Return ``True`` when ``plyunit._native.mesh`` is present in the binary."""
    try:
        return getattr(load_native(), "mesh", None) is not None
    except RuntimeError:
        return False


def load_mesh() -> NativeMeshModule:
    """Return the native mesh submodule from ``plyunit._native`` or fail fast."""
    native = load_native()
    sub = getattr(native, "mesh", None)
    if sub is None:
        raise RuntimeError(
            "Rust mesh module plyunit._native.mesh is not built into "
            "plyunit._native.pyd (no pure-Python fallback). Rebuild inside WSL "
            "Debian:\n"
            "  ./scripts/build_native_wsl.sh --rapier"
        )
    return cast("NativeMeshModule", sub)


def load_particle() -> NativeParticleModule:
    """Return the native ParticlePool submodule from ``plyunit._native``."""
    return load_native().particle


def load_transform() -> NativeTransformModule:
    """Return the native TransformStore submodule from ``plyunit._native``."""
    return load_native().transform


def has_imgui() -> bool:
    """Return ``True`` when ``plyunit._native`` was built with ``--imgui``."""
    try:
        return getattr(load_native(), "imgui", None) is not None
    except RuntimeError:
        return False


def load_imgui() -> NativeImGuiModule:
    """Return the optional native ImGui GL3 submodule, or fail fast."""
    native = load_native()
    sub = getattr(native, "imgui", None)
    if sub is None:
        raise RuntimeError(
            "Rust ImGui module plyunit._native.imgui is not built into "
            "plyunit._native.pyd. Rebuild with the optional imgui feature inside WSL "
            "Debian:\n"
            "  ./scripts/build_native_wsl.sh --imgui"
        )
    return cast("NativeImGuiModule", sub)


def has_physics() -> bool:
    """Return ``True`` when ``plyunit._native`` was built with ``--rapier``."""
    try:
        return getattr(load_native(), "physics", None) is not None
    except RuntimeError:
        return False


def load_physics() -> NativePhysicsModule:
    """Return the optional native Rapier physics submodule, or fail fast."""
    native = load_native()
    sub = getattr(native, "physics", None)
    if sub is None:
        raise RuntimeError(
            "Rust physics module plyunit._native.physics (rapier2d) is not built into "
            "plyunit._native.pyd. Rebuild with the optional rapier feature inside WSL "
            "Debian:\n"
            "  ./scripts/build_native_wsl.sh --rapier"
        )
    return cast("NativePhysicsModule", sub)
