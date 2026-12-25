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
        NativeModule as NativeModule,
        NativeParticleModule as NativeParticleModule,
        NativeParticlePool as NativeParticlePool,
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
    NativeModule = Any
    NativeParticleModule = Any
    NativeParticlePool = Any
    NativeTransformModule = Any
    NativeTransformStore = Any

__all__ = (
    "NativeArrayView",
    "NativeBatchModule",
    "NativeBuffer",
    "NativeBufferModule",
    "NativeFrameBuffer",
    "NativeFrameBufferModule",
    "NativeModule",
    "NativeParticleModule",
    "NativeParticlePool",
    "NativeTransformModule",
    "NativeTransformStore",
    "load_batch",
    "load_buffer",
    "load_fb",
    "load_native",
    "load_particle",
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


def load_particle() -> NativeParticleModule:
    """Return the native ParticlePool submodule from ``plyunit._native``."""
    return load_native().particle


def load_transform() -> NativeTransformModule:
    """Return the native TransformStore submodule from ``plyunit._native``."""
    return load_native().transform
