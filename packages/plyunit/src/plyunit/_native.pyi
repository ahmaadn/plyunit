"""Type stubs for the unified Rust extension ``plyunit._native``."""

from __future__ import annotations

from collections.abc import Buffer, Iterator, Mapping
from typing import Any, Protocol, overload

from plyunit.core.units.node_unit import NodeUnit
from plyunit.core.units.transform_store import TransformStore

class NativeBuffer(Buffer):
    """Polymorphic contiguous Rust buffer implementing the Python Buffer Protocol."""

    def __init__(
        self,
        dtype: str,
        shape: int | tuple[int, ...],
        fill: Any = None,
    ) -> None: ...
    @classmethod
    def zeros(cls, dtype: str, shape: int | tuple[int, ...]) -> NativeBuffer: ...
    @classmethod
    def full(
        cls, dtype: str, shape: int | tuple[int, ...], value: Any
    ) -> NativeBuffer: ...
    @classmethod
    def empty_resizable(
        cls, dtype: str, cols: int = 1, capacity: int = 64
    ) -> NativeBuffer: ...
    @classmethod
    def from_sequence(
        cls, dtype: str, data: Any, cols: int | None = None
    ) -> NativeBuffer: ...
    @classmethod
    def from_buffer(
        cls, dtype: str, obj: Buffer, cols: int | None = None
    ) -> NativeBuffer: ...
    @property
    def dtype(self) -> str: ...
    @property
    def shape(self) -> tuple[int, ...]: ...
    @property
    def ndim(self) -> int: ...
    @property
    def rows(self) -> int: ...
    @property
    def cols(self) -> int: ...
    @property
    def size(self) -> int: ...
    @property
    def nbytes(self) -> int: ...
    @property
    def readonly(self) -> bool: ...
    def freeze(self) -> NativeBuffer: ...
    def copy(self) -> NativeBuffer: ...
    def clear(self) -> None: ...
    def resize_rows(self, new_rows: int, /) -> None: ...
    def slice_rows(self, start: int, stop: int, /) -> NativeBuffer: ...
    def concat_rows(self, other: NativeBuffer, /) -> NativeBuffer: ...
    def push_1(self, val: Any, /) -> None: ...
    def push_2(self, a: float, b: float, /) -> None: ...
    def push_4(self, a: float, b: float, c: float, d: float, /) -> None: ...
    def set_row_2(self, row: int, a: float, b: float, /) -> None: ...
    def set_row_4_u8(self, row: int, a: int, b: int, c: int, d: int, /) -> None: ...
    def get_2d(self, row: int, col: int, /) -> Any: ...
    def set_2d(self, row: int, col: int, value: Any, /) -> None: ...
    def clamp_reflect_2d(
        self,
        vel: NativeBuffer,
        min_x: float,
        max_x: float,
        min_y: float,
        max_y: float,
        /,
    ) -> None: ...
    def __len__(self) -> int: ...
    def __getitem__(self, key: Any) -> Any: ...
    def __setitem__(self, key: Any, value: Any) -> None: ...
    def __iter__(self) -> Iterator[Any]: ...

class NativeArrayView[T](Buffer):
    """Read-only sequence and buffer-protocol view over a native SoA column."""

    @property
    def dtype(self) -> str: ...
    @property
    def shape(self) -> tuple[int, ...]: ...
    @property
    def ndim(self) -> int: ...
    @property
    def rows(self) -> int: ...
    @property
    def cols(self) -> int: ...
    @property
    def size(self) -> int: ...
    @property
    def nbytes(self) -> int: ...
    @property
    def readonly(self) -> bool: ...
    def __len__(self) -> int: ...
    @overload
    def __getitem__(self, index: int) -> T: ...
    @overload
    def __getitem__(self, index: slice) -> NativeBuffer: ...
    @overload
    def __getitem__(self, index: tuple[int, int]) -> Any: ...
    def __getitem__(self, index: int | slice | tuple[int, int]) -> Any: ...
    def __iter__(self) -> Iterator[T]: ...

class NativeFrameBuffer:
    """Typed surface of the Rust ``NativeFrameBuffer`` class."""

    def __init__(self, capacity: int) -> None: ...
    @property
    def capacity(self) -> int: ...
    @property
    def count(self) -> int: ...
    @count.setter
    def count(self, value: int) -> None: ...
    @property
    def pos_xy(self) -> NativeArrayView[tuple[float, float]]: ...
    @property
    def size_wh(self) -> NativeArrayView[tuple[float, float]]: ...
    @property
    def origin_xy(self) -> NativeArrayView[tuple[float, float]]: ...
    @property
    def rotation_deg(self) -> NativeArrayView[float]: ...
    @property
    def rgba(self) -> NativeArrayView[tuple[int, int, int, int]]: ...
    @property
    def uv_rect(self) -> NativeArrayView[tuple[float, float, float, float]]: ...
    @property
    def tex_id(self) -> NativeArrayView[int]: ...
    @property
    def sort_key(self) -> NativeArrayView[float]: ...
    @property
    def layer(self) -> NativeArrayView[int]: ...
    @property
    def state_id(self) -> NativeArrayView[int]: ...
    @property
    def pass_hash(self) -> NativeArrayView[int]: ...
    @property
    def submit_index(self) -> NativeArrayView[int]: ...
    @property
    def depth_sorted(self) -> NativeArrayView[bool]: ...
    @property
    def screen_space(self) -> NativeArrayView[bool]: ...
    @property
    def g_pos(self) -> NativeArrayView[tuple[float, float]]: ...
    @property
    def g_size(self) -> NativeArrayView[tuple[float, float]]: ...
    @property
    def g_origin(self) -> NativeArrayView[tuple[float, float]]: ...
    @property
    def g_rot(self) -> NativeArrayView[float]: ...
    @property
    def g_rgba(self) -> NativeArrayView[tuple[int, int, int, int]]: ...
    @property
    def g_uv(self) -> NativeArrayView[tuple[float, float, float, float]]: ...
    @property
    def g_tex(self) -> NativeArrayView[int]: ...
    @property
    def g_run_starts(self) -> NativeArrayView[int]: ...
    @property
    def g_run_counts(self) -> NativeArrayView[int]: ...
    @property
    def g_run_tex(self) -> NativeArrayView[int]: ...
    def reset(self) -> None: ...
    def remaining(self) -> int: ...
    def append(
        self,
        px: float,
        py: float,
        sw: float,
        sh: float,
        ox: float,
        oy: float,
        rot: float,
        r: int,
        g: int,
        b: int,
        a: int,
        u0: float,
        v0: float,
        u1: float,
        v1: float,
        tex_id: int,
        sort_key: float,
        layer: int,
        state_id: int,
        pass_hash: int,
        submit_index: int,
        depth_sorted: bool,
        screen_space: bool,
        /,
    ) -> int: ...
    def append_batch(
        self,
        pos_xy: Buffer,
        pos_offset: int,
        n_write: int,
        size_wh_buf: Buffer | None,
        size_w: float,
        size_h: float,
        ox: float,
        oy: float,
        rot: float,
        r: int,
        g: int,
        b: int,
        a: int,
        u0: float,
        v0: float,
        u1: float,
        v1: float,
        tex_id: int,
        sort_key: float,
        layer: int,
        state_id: int,
        pass_hash: int,
        submit_index_start: int,
        depth_sorted: bool,
        screen_space: bool,
        /,
    ) -> int: ...
    def append_shaped_text(
        self,
        offsets_xy: Buffer,
        sizes_wh: Buffer,
        uv_rects: Buffer,
        src_offset: int,
        n_write: int,
        px: float,
        py: float,
        ox: float,
        oy: float,
        rot: float,
        r: int,
        g: int,
        b: int,
        a: int,
        tex_id: int,
        sort_key: float,
        layer: int,
        state_id: int,
        pass_hash: int,
        submit_index_start: int,
        depth_sorted: bool,
        screen_space: bool,
        /,
    ) -> int: ...
    def append_nine_patch(
        self,
        px: float,
        py: float,
        dest_w: float,
        dest_h: float,
        ox: float,
        oy: float,
        rot: float,
        u0: float,
        v0: float,
        u1: float,
        v1: float,
        tex_w: float,
        tex_h: float,
        left_px: float,
        top_px: float,
        right_px: float,
        bottom_px: float,
        layout_code: int,
        r: int,
        g: int,
        b: int,
        a: int,
        tex_id: int,
        sort_key: float,
        layer: int,
        state_id: int,
        pass_hash: int,
        submit_index_start: int,
        depth_sorted: bool,
        screen_space: bool,
        /,
    ) -> int: ...
    def filter_pass(
        self,
        pass_hashes: list[int] | None = None,
        min_layer: int | None = None,
        max_layer: int | None = None,
    ) -> int: ...
    def plan_fast_dispatch(self) -> list[tuple[int, int, int]]: ...
    def merged_sprite_records(self) -> list[tuple[int, float, int, int, int]]: ...
    def prepare_flush_ordered_range(
        self, start: int, end: int, /
    ) -> tuple[bool, int, int]: ...
    def prepare_flush_all(self) -> tuple[bool, int, int]: ...
    def prepare_flush_indices(
        self, indices_buf: Buffer, count: int, /
    ) -> tuple[bool, int, int]: ...

class NativeParticlePool:
    """Typed surface of the Rust ``NativeParticlePool`` class."""

    def __init__(
        self,
        initial_capacity: int,
        max_alive: int,
        seed: int | None = None,
    ) -> None: ...
    @property
    def count(self) -> int: ...
    @property
    def capacity(self) -> int: ...
    @property
    def max_alive(self) -> int: ...
    @property
    def pos_x(self) -> NativeArrayView[float]: ...
    @property
    def pos_y(self) -> NativeArrayView[float]: ...
    @property
    def vel_x(self) -> NativeArrayView[float]: ...
    @property
    def vel_y(self) -> NativeArrayView[float]: ...
    @property
    def age(self) -> NativeArrayView[float]: ...
    @property
    def lifetime(self) -> NativeArrayView[float]: ...
    @property
    def decay_rate(self) -> NativeArrayView[float]: ...
    @property
    def size(self) -> NativeArrayView[float]: ...
    @property
    def rotation(self) -> NativeArrayView[float]: ...
    @property
    def angular_velocity(self) -> NativeArrayView[float]: ...
    @property
    def tint(self) -> NativeArrayView[tuple[int, int, int, int]]: ...
    @property
    def acc_x(self) -> NativeArrayView[float]: ...
    @property
    def acc_y(self) -> NativeArrayView[float]: ...
    @property
    def vel_cap_x(self) -> NativeArrayView[float]: ...
    @property
    def vel_cap_y(self) -> NativeArrayView[float]: ...
    @property
    def norm_x(self) -> NativeArrayView[float]: ...
    @property
    def norm_y(self) -> NativeArrayView[float]: ...
    @property
    def bounce(self) -> NativeArrayView[float]: ...
    @property
    def collides(self) -> NativeArrayView[bool]: ...
    @property
    def behavior_id(self) -> NativeArrayView[int]: ...
    @property
    def has_texture(self) -> NativeArrayView[bool]: ...
    @property
    def source_rect(self) -> NativeArrayView[tuple[float, float, float, float]]: ...
    @property
    def has_source(self) -> NativeArrayView[bool]: ...
    @property
    def anim_id(self) -> NativeArrayView[int]: ...
    @property
    def anim_fps(self) -> NativeArrayView[float]: ...
    @property
    def anim_loop(self) -> NativeArrayView[bool]: ...
    @property
    def anim_phase(self) -> NativeArrayView[float]: ...
    def clear(self) -> None: ...
    def grow(self) -> bool: ...
    def alloc_single(
        self,
        bid: int,
        px: float,
        py_pos: float,
        vx: float,
        vy: float,
        advance: float,
        decay_rate: float,
        /,
    ) -> int: ...
    def alloc_burst(
        self,
        n_spawn: int,
        bid: int,
        px: float,
        py_pos: float,
        spd_lo: float,
        spd_hi: float,
        ang_lo: float,
        ang_hi: float,
        spawn_radius: float,
        advance: float,
        decay_rate: float,
        /,
    ) -> tuple[int, int]: ...
    def rollback(self, start_count: int, /) -> None: ...
    def prepare_behavior_groups(self, n: int, /) -> list[tuple[int, int]]: ...
    def step_age_rot(self, n: int, dt: float, /) -> None: ...
    def step_physics(
        self,
        n: int,
        dt: float,
        solid_grid: Buffer | None = None,
        origin_gx: int = 0,
        origin_gy: int = 0,
        grid_w: int = 0,
        grid_h: int = 0,
        tile_size: float = 1.0,
        eps: float = 0.001,
        query_cb: Any = None,
    ) -> None: ...
    def compact(self, n: int, cur_n: int, /) -> int: ...
    def active_anim_ids(self, start: int, stop: int, /) -> list[int]: ...
    def update_anim_clip(
        self,
        start: int,
        stop: int,
        aid: int,
        clip_rects: Buffer,
        frame_count: int,
        clip_frames: tuple[Any, ...] | None = None,
    ) -> None: ...
    def has_circles_and_sprites(self, n: int, /) -> tuple[bool, bool]: ...
    def submit_circles_to_fb(
        self,
        n: int,
        start_i: int,
        fb: NativeFrameBuffer,
        circle_tex_id: int,
        sort_key: float,
        layer: int,
        state_id: int,
        pass_hash: int,
        submit_index_start: int,
        depth_sorted: bool,
        screen_space: bool,
        /,
    ) -> tuple[int, int]: ...
    def submit_sprites_to_fb(
        self,
        n: int,
        start_i: int,
        fb: NativeFrameBuffer,
        tex_meta_dict: dict[Any, Any],
        resolve_cb: Any,
        center_sprites: bool,
        sort_key: float,
        layer: int,
        state_id: int,
        pass_hash: int,
        submit_index_start: int,
        depth_sorted: bool,
        screen_space: bool,
        /,
    ) -> tuple[int, int]: ...
    def get_texture(self, idx: int, /) -> Any: ...
    def set_texture_at(self, idx: int, tex: Any, /) -> None: ...
    def offset_source_rect_at(self, idx: int, dx: float, dy: float, /) -> None: ...
    def set_anim_texture_for_clip(self, n: int, aid: int, tex: Any, /) -> None: ...
    def target_count(self, tk: int, a: int, b: int, /) -> int: ...
    def first_index(self, tk: int, a: int, b: int, /) -> int | None: ...
    def rand_uniform_scalar(self, low: float, high: float, /) -> float: ...
    def rand_int_scalar(self, low: int, high: int, /) -> int: ...
    def life_progress_at(self, idx: int, /) -> float: ...
    def life_ratio_at(self, idx: int, /) -> float: ...
    def set_pos(self, tk: int, a: int, b: int, x: float, y: float, /) -> None: ...
    def add_pos(self, tk: int, a: int, b: int, dx: float, dy: float, /) -> None: ...
    def set_vel(self, tk: int, a: int, b: int, vx: float, vy: float, /) -> None: ...
    def set_vel_x(self, tk: int, a: int, b: int, v: float, /) -> None: ...
    def set_vel_y(self, tk: int, a: int, b: int, v: float, /) -> None: ...
    def add_vel(self, tk: int, a: int, b: int, dvx: float, dvy: float, /) -> None: ...
    def add_vel_x(self, tk: int, a: int, b: int, dv: float, /) -> None: ...
    def add_vel_y(self, tk: int, a: int, b: int, dv: float, /) -> None: ...
    def mul_vel(self, tk: int, a: int, b: int, sx: float, sy: float, /) -> None: ...
    def set_acc(self, tk: int, a: int, b: int, ax: float, ay: float, /) -> None: ...
    def set_acc_x(self, tk: int, a: int, b: int, ax: float, /) -> None: ...
    def set_acc_y(self, tk: int, a: int, b: int, ay: float, /) -> None: ...
    def set_vel_cap(self, tk: int, a: int, b: int, cx: float, cy: float, /) -> None: ...
    def set_vel_cap_x(self, tk: int, a: int, b: int, cx: float, /) -> None: ...
    def set_vel_cap_y(self, tk: int, a: int, b: int, cy: float, /) -> None: ...
    def set_drag(self, tk: int, a: int, b: int, nx: float, ny: float, /) -> None: ...
    def set_norm_x(self, tk: int, a: int, b: int, nx: float, /) -> None: ...
    def set_norm_y(self, tk: int, a: int, b: int, ny: float, /) -> None: ...
    def set_bounce(self, tk: int, a: int, b: int, val: float, /) -> None: ...
    def set_collides(self, tk: int, a: int, b: int, flag: bool, /) -> None: ...
    def set_age(self, tk: int, a: int, b: int, val: float, /) -> None: ...
    def set_lifetime(self, tk: int, a: int, b: int, val: float, /) -> None: ...
    def set_decay_rate(self, tk: int, a: int, b: int, val: float, /) -> None: ...
    def set_size(self, tk: int, a: int, b: int, val: float, /) -> None: ...
    def add_size(self, tk: int, a: int, b: int, delta: float, /) -> None: ...
    def mul_size(self, tk: int, a: int, b: int, scale: float, /) -> None: ...
    def set_rotation(self, tk: int, a: int, b: int, deg: float, /) -> None: ...
    def add_rotation(self, tk: int, a: int, b: int, delta: float, /) -> None: ...
    def set_angular_velocity(self, tk: int, a: int, b: int, val: float, /) -> None: ...
    def set_tint(
        self, tk: int, a: int, b: int, r: float, g: float, bl: float, al: float, /
    ) -> None: ...
    def set_alpha(self, tk: int, a: int, b: int, alpha: float, /) -> None: ...
    def set_size_random(
        self, tk: int, a: int, b: int, lo: float, hi: float, /
    ) -> None: ...
    def set_lifetime_random(
        self, tk: int, a: int, b: int, lo: float, hi: float, /
    ) -> None: ...
    def set_rotation_random(
        self, tk: int, a: int, b: int, lo: float, hi: float, /
    ) -> None: ...
    def set_angular_velocity_random(
        self, tk: int, a: int, b: int, lo: float, hi: float, /
    ) -> None: ...
    def set_vel_random(
        self,
        tk: int,
        a: int,
        b: int,
        vx_lo: float,
        vx_hi: float,
        vy_lo: float,
        vy_hi: float,
        /,
    ) -> None: ...
    def add_vel_random(
        self,
        tk: int,
        a: int,
        b: int,
        dvx_lo: float,
        dvx_hi: float,
        dvy_lo: float,
        dvy_hi: float,
        scale: float,
        /,
    ) -> None: ...
    def add_vel_x_random(
        self, tk: int, a: int, b: int, lo: float, hi: float, scale: float, /
    ) -> None: ...
    def add_vel_y_random(
        self, tk: int, a: int, b: int, lo: float, hi: float, scale: float, /
    ) -> None: ...
    def set_alpha_from_life(
        self, tk: int, a: int, b: int, max_alpha: float, invert: bool, /
    ) -> None: ...
    def lerp_size_by_life(
        self, tk: int, a: int, b: int, start_size: float, end_size: float, /
    ) -> None: ...
    def lerp_tint_by_life(
        self,
        tk: int,
        a: int,
        b: int,
        sr: float,
        sg: float,
        sb: float,
        sa: float,
        er: float,
        eg: float,
        eb: float,
        ea: float,
        /,
    ) -> None: ...
    def set_anim_phase_random(
        self, tk: int, a: int, b: int, lo: float, hi: float, /
    ) -> None: ...
    def set_texture(self, tk: int, a: int, b: int, tex: Any, /) -> None: ...
    def set_source_rect(
        self, tk: int, a: int, b: int, rect: tuple[float, float, float, float] | None, /
    ) -> None: ...
    def set_asset_handle(self, tk: int, a: int, b: int, tex: Any, /) -> None: ...
    def bind_animation(
        self,
        tk: int,
        a: int,
        b: int,
        first_frame: Any,
        clip_id: int,
        fps: float,
        loop_anim: bool,
        phase: float,
        phase_range: tuple[float, float] | None,
        /,
    ) -> None: ...

class NativeTransformStore:
    """Typed surface of the Rust ``NativeTransformStore`` class."""

    def __init__(self, capacity: int = 64) -> None: ...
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
    def sync(self) -> NativeBuffer: ...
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

class NativeBufferModule(Protocol):
    """Typed surface of the ``plyunit._native.buffer`` Rust submodule."""

    NativeBuffer: type[NativeBuffer]
    def version(self) -> str: ...

class NativeBatchModule(Protocol):
    """Typed surface of the ``plyunit._native.batch`` Rust submodule."""

    def set_rlgl(self, dispatch: Mapping[str, int], /) -> None: ...
    def clear_rlgl(self) -> None: ...
    def has_rlgl(self) -> int: ...
    def ubr_init(self, max_sprites: int, /) -> None: ...
    def ubr_is_ready(self) -> int: ...
    def ubr_shutdown(self) -> None: ...
    def ubr_submit_frame(
        self,
        pos: Buffer,
        size: Buffer,
        origin: Buffer,
        rotation: Buffer,
        rgba: Buffer,
        uv: Buffer,
        run_starts: Buffer,
        run_counts: Buffer,
        run_tex_ids: Buffer,
        n_sprites: int,
        n_runs: int,
        /,
    ) -> int: ...
    def version(self) -> str: ...

class NativeFrameBufferModule(Protocol):
    """Typed surface of the ``plyunit._native.fb`` Rust submodule."""

    NativeFrameBuffer: type[NativeFrameBuffer]
    def runs_from_ordered(self, tex_id: Buffer, count: int, /) -> NativeBuffer: ...
    def build_runs(
        self, tex_id: Buffer, count: int, /
    ) -> tuple[NativeBuffer, NativeBuffer]: ...
    def build_depth_runs(
        self, tex_id: Buffer, sort_key: Buffer, count: int, /
    ) -> tuple[NativeBuffer, NativeBuffer]: ...
    def version(self) -> str: ...

class NativeParticleModule(Protocol):
    """Typed surface of the ``plyunit._native.particle`` Rust submodule."""

    NativeParticlePool: type[NativeParticlePool]
    def version(self) -> str: ...

class NativePhysicsWorld:
    """Typed surface of the Rust ``NativePhysicsWorld`` (rapier2d) class."""

    def __init__(
        self,
        gravity_x: float = 0.0,
        gravity_y: float = 900.0,
        length_unit: float = 100.0,
        iterations: int = 4,
        damping: float = 1.0,
        sleep_time_threshold: float = 0.5,
        idle_speed_threshold: float = 10.0,
    ) -> None: ...
    @property
    def gravity(self) -> tuple[float, float]: ...
    def set_gravity(self, gx: float, gy: float) -> None: ...
    def set_iterations(self, iterations: int) -> None: ...
    def set_damping(self, damping: float) -> None: ...
    def set_sleeping(self, enabled: bool, threshold: float) -> None: ...
    def set_one_way_enabled(self, enabled: bool) -> None: ...
    def set_body_active(self, handle: int, enabled: bool) -> None: ...
    def add_body(
        self,
        handle: int,
        kind: int,
        x: float,
        y: float,
        rotation_deg: float,
        mass: float,
        fixed_rotation: bool,
        gravity_scale: float,
        linear_damping: float,
        angular_damping: float,
        shapes: list[tuple[Any, ...]],
    ) -> None: ...
    def remove_body(self, handle: int) -> None: ...
    def replace_shapes(
        self,
        handle: int,
        mass: float,
        fixed_rotation: bool,
        shapes: list[tuple[Any, ...]],
        gravity_scale: float | None = None,
        linear_damping: float | None = None,
        angular_damping: float | None = None,
    ) -> None: ...
    def clear_statics(self) -> None: ...
    def apply_force(self, handle: int, fx: float, fy: float) -> None: ...
    def apply_force_at_point(
        self, handle: int, fx: float, fy: float, px: float, py: float
    ) -> None: ...
    def apply_impulse(self, handle: int, ix: float, iy: float) -> None: ...
    def apply_impulse_at_point(
        self, handle: int, ix: float, iy: float, px: float, py: float
    ) -> None: ...
    def get_velocity(self, handle: int) -> tuple[float, float]: ...
    def set_velocity(self, handle: int, vx: float, vy: float) -> None: ...
    def get_angular_velocity(self, handle: int) -> float: ...
    def set_angular_velocity(self, handle: int, deg_per_sec: float) -> None: ...
    def is_sleeping(self, handle: int) -> bool: ...
    def wake(self, handle: int) -> None: ...
    def sleep(self, handle: int) -> None: ...
    def get_body_state(self, handle: int) -> tuple[float, float, float] | None: ...
    def get_body_interpolated(
        self, handle: int, alpha: float
    ) -> tuple[float, float, float] | None: ...
    def set_body_state(
        self,
        handle: int,
        x: float | None = None,
        y: float | None = None,
        rotation_deg: float | None = None,
        vx: float | None = None,
        vy: float | None = None,
    ) -> None: ...
    def set_kinematic_target(
        self, handle: int, tx: float, ty: float, trot_deg: float, dt: float
    ) -> None: ...
    def bind_transform_slot(
        self,
        handle: int,
        store: NativeTransformStore,
        slot: int,
        is_dynamic: bool,
    ) -> None: ...
    def unbind_transform_slot(self, handle: int) -> None: ...
    def sync_bound_kinematics(
        self,
        store: NativeTransformStore,
        dt: float,
    ) -> None: ...
    def sync_bound_dynamics(
        self,
        store: NativeTransformStore,
    ) -> NativeBuffer: ...
    def step(
        self, dt: float
    ) -> tuple[
        float,
        int,
        int,
        int,
        list[tuple[bool, bool, int, int, float, float, float, float, float]],
    ]: ...
    def get_shape_bounds(
        self, handle: int
    ) -> list[tuple[float, float, float, float]]: ...
    def contact_points(self) -> list[tuple[float, float]]: ...
    def point_query(
        self,
        x: float,
        y: float,
        max_distance: float,
        layer: int,
        mask: int,
        group: int,
    ) -> list[int]: ...
    def ray_cast_detailed(
        self,
        sx: float,
        sy: float,
        ex: float,
        ey: float,
        radius: float,
        layer: int,
        mask: int,
        group: int,
        exclude_one_way: bool = False,
    ) -> list[tuple[int, float, float, float, float, float]]: ...
    def ray_cast(
        self,
        sx: float,
        sy: float,
        ex: float,
        ey: float,
        radius: float,
        layer: int,
        mask: int,
        group: int,
        exclude_one_way: bool = False,
    ) -> list[tuple[int, float, float, float]]: ...
    def shape_cast(
        self,
        shape_kind: int,
        p0: float,
        p1: float,
        sx: float,
        sy: float,
        ex: float,
        ey: float,
        rotation_deg: float,
        layer: int,
        mask: int,
        group: int,
        exclude_handle: int = 0,
        p2: float = 0.0,
        stop_at_penetration: bool = True,
        exclude_one_way: bool = False,
        exclude_sensors: bool = False,
    ) -> list[tuple[int, float, float, float, float, float]]: ...
    def area_query(
        self,
        min_x: float,
        min_y: float,
        max_x: float,
        max_y: float,
        layer: int,
        mask: int,
        group: int,
    ) -> list[int]: ...
    def query_aabb_fast(
        self, min_x: float, min_y: float, max_x: float, max_y: float
    ) -> list[int]: ...
    def add_pin_joint(
        self,
        handle_a: int,
        handle_b: int,
        ax: float,
        ay: float,
        bx: float,
        by: float,
    ) -> int: ...
    def add_distance_joint(
        self,
        handle_a: int,
        handle_b: int,
        ax: float,
        ay: float,
        bx: float,
        by: float,
        rest_length: float,
        stiffness: float,
        damping: float,
    ) -> int: ...
    def remove_joint(self, joint_id: int) -> None: ...
    def joint_count(self) -> int: ...

class NativePhysicsModule(Protocol):
    """Typed surface of the optional ``plyunit._native.physics`` Rust submodule."""

    NativePhysicsWorld: type[NativePhysicsWorld]
    def version(self) -> str: ...

class NativeMeshGeometry:
    """Typed surface of the Rust ``NativeMeshGeometry`` class."""

    def __init__(
        self,
        positions: Buffer,
        vertex_count: int,
        *,
        uvs: Buffer | None = None,
        colors: Buffer | None = None,
        indices: Buffer | None = None,
        index_count: int = 0,
        primitive: int = 0,
    ) -> None: ...
    @property
    def vertex_count(self) -> int: ...
    @property
    def index_count(self) -> int: ...
    @property
    def primitive(self) -> int: ...
    @property
    def revision(self) -> int: ...
    @property
    def bounds(self) -> tuple[float, float, float, float] | None: ...
    def set_mesh(
        self,
        positions: Buffer,
        vertex_count: int,
        *,
        uvs: Buffer | None = None,
        colors: Buffer | None = None,
        indices: Buffer | None = None,
        index_count: int = 0,
        primitive: int = 0,
    ) -> None: ...
    def update_positions(
        self,
        positions: Buffer,
        vertex_count: int,
    ) -> None: ...
    def positions_buffer(self) -> NativeBuffer: ...
    def uvs_buffer(self) -> NativeBuffer: ...
    def indices_buffer(self) -> NativeBuffer: ...

class NativeMeshModule(Protocol):
    """Typed surface of the ``plyunit._native.mesh`` Rust submodule."""

    NativeMeshGeometry: type[NativeMeshGeometry]
    def build_line_strip(
        self,
        points: Buffer,
        point_count: int,
        width: float,
        closed: bool,
        joint_mode: int,
        cap_mode: int,
        sharp_limit: float,
        texture_mode: int,
        gradient_rgba: Buffer | None = None,
        gradient_count: int = 0,
        target: NativeMeshGeometry | None = None,
        antialiased: bool = False,
    ) -> NativeMeshGeometry: ...
    def build_shape_mesh(
        self,
        kind: int,
        params: tuple[float, float, float, float, int],
        *,
        points: Buffer | None = None,
        point_count: int = 0,
        fill_rgba: tuple[int, int, int, int] | None = None,
        stroke_rgba: tuple[int, int, int, int] | None = None,
        stroke_width: float = 0.0,
        target: NativeMeshGeometry | None = None,
    ) -> NativeMeshGeometry: ...
    def set_rlgl(self, dispatch: Mapping[str, int], /) -> None: ...
    def set_sampler_loc(self, sampler_uniform_loc: int, /) -> None: ...
    def clear_rlgl(self) -> None: ...
    def has_rlgl(self) -> int: ...
    def mesh_init(self, max_vertices: int, max_indices: int, /) -> None: ...
    def mesh_resize(self, max_vertices: int, max_indices: int, /) -> None: ...
    def mesh_capacity(self) -> tuple[int, int]: ...
    def mesh_shutdown(self) -> None: ...
    def mesh_is_ready(self) -> int: ...
    def mesh_submit(
        self,
        geometry: NativeMeshGeometry,
        px: float,
        py: float,
        ox: float,
        oy: float,
        scale_x: float,
        scale_y: float,
        rot_deg: float,
        r: int,
        g: int,
        b: int,
        a: int,
        tex_id: int,
        /,
    ) -> int: ...
    def version(self) -> str: ...

class NativeImGuiGL3:
    """Typed surface of the Rust ``NativeImGuiGL3`` OpenGL 3.3 renderer."""

    def __init__(
        self,
        gl_funcs: Mapping[str, int],
        vertex_size: int,
        pos_offset: int,
        uv_offset: int,
        col_offset: int,
        index_size: int,
    ) -> None: ...
    @property
    def max_texture_size(self) -> int: ...
    def update_textures(self, textures: Any) -> None: ...
    def render(
        self,
        draw_data: Any,
        textures: Any,
        display_width: float,
        display_height: float,
        scale_x: float,
        scale_y: float,
    ) -> None: ...
    def destroy_all_textures(self, textures: Any) -> None: ...
    def shutdown(self, textures: Any) -> None: ...

class NativeImGuiModule(Protocol):
    """Typed surface of the ``plyunit._native.imgui`` Rust submodule."""

    NativeImGuiGL3: type[NativeImGuiGL3]
    def validate_texture_pixels_ptr(
        self,
        vec_addr: int,
        index: int,
        unique_id: int,
        status: int,
        tex_id: int,
        format: int,
        width: int,
        height: int,
        bytes_per_pixel: int,
        first_byte: int,
    ) -> int: ...
    def version(self) -> str: ...

class NativeTransformModule(Protocol):
    """Typed surface of the ``plyunit._native.transform`` Rust submodule."""

    NativeTransformStore: type[NativeTransformStore]
    def version(self) -> str: ...

class NativeModule(Protocol):
    """Typed surface of the root ``plyunit._native`` Rust extension."""

    @property
    def buffer(self) -> NativeBufferModule: ...
    @property
    def batch(self) -> NativeBatchModule: ...
    @property
    def fb(self) -> NativeFrameBufferModule: ...
    @property
    def imgui(self) -> NativeImGuiModule | None: ...
    @property
    def mesh(self) -> NativeMeshModule: ...
    @property
    def particle(self) -> NativeParticleModule: ...
    @property
    def physics(self) -> NativePhysicsModule | None: ...
    @property
    def transform(self) -> NativeTransformModule: ...
    def version(self) -> str: ...

buffer: NativeBufferModule
batch: NativeBatchModule
fb: NativeFrameBufferModule
imgui: NativeImGuiModule | None
mesh: NativeMeshModule
particle: NativeParticleModule
physics: NativePhysicsModule | None
transform: NativeTransformModule

def version() -> str: ...
