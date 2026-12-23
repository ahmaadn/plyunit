"""Centralized fail-fast loader and typed interfaces for ``plyunit._native``."""

from __future__ import annotations

import importlib
from collections.abc import Buffer, Iterator, Mapping
from typing import TYPE_CHECKING, Any, Protocol, cast, overload

if TYPE_CHECKING:
    import numpy as np
    import numpy.typing as npt

    from plyunit.core.units.node_unit import NodeUnit
    from plyunit.core.units.transform_store import TransformStore

__all__ = (
    "NativeArrayView",
    "NativeBatchModule",
    "NativeFrameBufferModule",
    "NativeModule",
    "NativeParticleModule",
    "NativeTransformModule",
    "NativeTransformStore",
    "load_batch",
    "load_fb",
    "load_native",
    "load_particle",
    "load_transform",
)


class NativeBatchModule(Protocol):
    """Typed surface of the ``plyunit._native.batch`` C submodule."""

    def set_rlgl(self, dispatch: Mapping[str, int], /) -> None:
        """Hand rlgl/GL function addresses and constants to the extension."""
        ...

    def clear_rlgl(self) -> None:
        """Clear the bound rlgl/GL dispatch pointers."""
        ...

    def has_rlgl(self) -> bool:
        """Return whether :meth:`set_rlgl` took effect."""
        ...

    def ubr_init(self, max_sprites: int, /) -> None:
        """Allocate the persistent VBO/EBO for ``max_sprites`` sprites."""
        ...

    def ubr_is_ready(self) -> bool:
        """Return whether :meth:`ubr_init` completed."""
        ...

    def ubr_shutdown(self) -> None:
        """Free the native buffers."""
        ...

    def ubr_submit_frame(
        self,
        pos: npt.NDArray[np.float32],
        size: npt.NDArray[np.float32],
        origin: npt.NDArray[np.float32],
        rotation: npt.NDArray[np.float32],
        rgba: npt.NDArray[np.uint8],
        uv: npt.NDArray[np.float32],
        run_starts: npt.NDArray[np.int32],
        run_counts: npt.NDArray[np.int32],
        run_tex_ids: npt.NDArray[np.uint32],
        n_sprites: int,
        n_runs: int,
        /,
    ) -> None:
        """Expand, upload and draw one frame of sprites."""
        ...

    def version(self) -> str:
        """Return the batch submodule version string."""
        ...


class NativeFrameBufferModule(Protocol):
    """Typed surface of the ``plyunit._native.fb`` C submodule."""

    def fb_bind_buffers(self, *args: Any) -> Any:
        """Bind writable SoA FrameBuffer NumPy arrays into a native capsule."""
        ...

    def fb_append(self, *args: Any) -> None:
        """Write one sprite's SoA fields into the bound FrameBuffer capsule."""
        ...


class NativeParticleModule(Protocol):
    """Typed surface of the ``plyunit._native.particle`` C submodule."""

    def pool_bind(self, *args: Any) -> Any:
        """Bind ParticlePool SoA arrays into a native capsule."""
        ...

    def step_age_rot(self, pool_cap: Any, n: int, dt: float) -> None:
        """Advance age and rotation for ``n`` active particles."""
        ...

    def step_physics(
        self,
        pool_cap: Any,
        n: int,
        dt: float,
        solid_grid: Any,
        origin_gx: int,
        origin_gy: int,
        grid_w: int,
        grid_h: int,
        tile_size: float,
        eps: float,
        query_cb: Any,
    ) -> None:
        """Integrate velocity, drag, position, and tile/callback collisions."""
        ...

    def compact(self, pool_cap: Any, n: int, cur_n: int) -> int:
        """Compact dead particles and preserve newly spawned tail particles."""
        ...

    def update_anim_clip(
        self,
        pool_cap: Any,
        start: int,
        end: int,
        aid: int,
        clip_rects: Any,
        frame_count: int,
        clip_frames: Any,
    ) -> None:
        """Update spritesheet frame rectangles for one animation clip ID."""
        ...

    def submit_circles_to_fb(self, *args: Any) -> tuple[int, int]:
        """Write untextured circle particles directly into FrameBuffer SoA."""
        ...

    def submit_sprites_to_fb(self, *args: Any) -> tuple[int, int]:
        """Write textured/animated particles directly into FrameBuffer SoA."""
        ...

    def version(self) -> str:
        """Return the particle submodule version string."""
        ...


class NativeArrayView[T](Buffer, Protocol):
    """Read-only sequence and buffer-protocol view over a C SoA column."""

    def __len__(self) -> int: ...

    @overload
    def __getitem__(self, index: int) -> T: ...

    @overload
    def __getitem__(self, index: slice) -> list[T]: ...

    def __getitem__(self, index: int | slice) -> T | list[T]: ...

    def __iter__(self) -> Iterator[T]: ...


class NativeTransformStore(Protocol):
    """Typed surface of the C ``NativeTransformStore`` class."""

    @property
    def count(self) -> int: ...

    @property
    def capacity(self) -> int: ...

    @property
    def nodes(self) -> list[NodeUnit | None]: ...

    @property
    def local_x(self) -> NativeArrayView[float]: ...

    @property
    def local_y(self) -> NativeArrayView[float]: ...

    @property
    def local_rot(self) -> NativeArrayView[float]: ...

    @property
    def local_sx(self) -> NativeArrayView[float]: ...

    @property
    def local_sy(self) -> NativeArrayView[float]: ...

    @property
    def world_x(self) -> NativeArrayView[float]: ...

    @property
    def world_y(self) -> NativeArrayView[float]: ...

    @property
    def world_rot(self) -> NativeArrayView[float]: ...

    @property
    def world_sx(self) -> NativeArrayView[float]: ...

    @property
    def world_sy(self) -> NativeArrayView[float]: ...

    @property
    def prev_world_x(self) -> NativeArrayView[float]: ...

    @property
    def prev_world_y(self) -> NativeArrayView[float]: ...

    @property
    def prev_world_rot(self) -> NativeArrayView[float]: ...

    @property
    def prev_world_sx(self) -> NativeArrayView[float]: ...

    @property
    def prev_world_sy(self) -> NativeArrayView[float]: ...

    @property
    def parent(self) -> NativeArrayView[int]: ...

    @property
    def first_child(self) -> NativeArrayView[int]: ...

    @property
    def next_sibling(self) -> NativeArrayView[int]: ...

    @property
    def dirty(self) -> NativeArrayView[bool]: ...

    @property
    def fresh(self) -> NativeArrayView[bool]: ...

    def bind(self, py_store: TransformStore, node: NodeUnit, /) -> int: ...
    def unbind(self, py_store: TransformStore, node: NodeUnit, /) -> None: ...
    def reparent(
        self, py_store: TransformStore, node: NodeUnit, new_parent: NodeUnit | None, /
    ) -> None: ...
    def begin_suppress_topo(self) -> None: ...
    def end_suppress_topo(self) -> None: ...
    def write_local(
        self,
        index: int,
        x: float | None,
        y: float | None,
        rot: float | None,
        sx: float | None,
        sy: float | None,
        /,
    ) -> None: ...
    def mark_dirty_subtree(self, index: int, /) -> None: ...
    def apply_physics_state(
        self,
        index: int,
        local_pos: tuple[float, float],
        local_rot: float,
        world_pos: tuple[float, float],
        world_rot: float,
        previous_world_pos: tuple[float, float],
        previous_world_rot: float,
        previous_world_scale: tuple[float, float] | None,
        world_scale: tuple[float, float] | None,
        /,
    ) -> None: ...
    def reset_interpolation(self, index: int, /) -> None: ...
    def sync(self) -> list[int]: ...
    def lerp_world(
        self, index: int, alpha: float, /
    ) -> tuple[tuple[float, float], float, tuple[float, float]]: ...
    def get_slot_transform(
        self, index: int, kind: int, /
    ) -> tuple[tuple[float, float], float, tuple[float, float]]: ...
    def get_slot_pos(self, index: int, kind: int, /) -> tuple[float, float]: ...
    def get_slot_rot(self, index: int, kind: int, /) -> float: ...
    def get_slot_scale(self, index: int, kind: int, /) -> tuple[float, float]: ...
    def set_slot_transform(
        self,
        index: int,
        kind: int,
        x: float,
        y: float,
        rot: float,
        sx: float,
        sy: float,
        /,
    ) -> None: ...
    def set_slot_pos(self, index: int, kind: int, x: float, y: float, /) -> None: ...
    def set_slot_rot(self, index: int, kind: int, rot: float, /) -> None: ...
    def set_slot_scale(
        self, index: int, kind: int, sx: float, sy: float, /
    ) -> None: ...
    def get_dirty(self, index: int, /) -> bool: ...
    def set_dirty(self, index: int, value: bool, /) -> None: ...


class NativeTransformModule(Protocol):
    """Typed surface of the ``plyunit._native.transform`` C submodule."""

    def NativeTransformStore(self, capacity: int = 64) -> _NativeTransformStore: ...

    def version(self) -> str: ...


_NativeTransformStore = NativeTransformStore


class NativeModule(Protocol):
    """Typed surface of the root ``plyunit._native`` C extension."""

    @property
    def batch(self) -> NativeBatchModule: ...

    @property
    def fb(self) -> NativeFrameBufferModule: ...

    @property
    def particle(self) -> NativeParticleModule: ...

    @property
    def transform(self) -> NativeTransformModule: ...

    def version(self) -> str: ...


def load_native() -> NativeModule:
    """Import ``plyunit._native`` or fail fast without a Python/NumPy fallback."""
    try:
        module = importlib.import_module("plyunit._native")
    except Exception as exc:
        raise RuntimeError(
            "C-extension plyunit._native is required (no NumPy/Python fallback). "
            "Reinstall with a C compiler available:\n"
            "  uv sync --reinstall-package plyunit-native\n"
            "  cd packages/plyunit-native && "
            "python setup.py build_ext --inplace --compiler=mingw32\n"
            "See also: ./init.sh and ./verify.sh in the repository root."
        ) from exc
    return cast("NativeModule", module)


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
