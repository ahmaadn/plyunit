"""Frame buffer backed by native-owned Rust SoA (`plyunit._native.fb`).

Allocated once; reset per frame. UV is resolved at submit time. Vertex
expansion, pass filtering, sorting, gather, and run-building all execute in Rust.
"""

from __future__ import annotations

from collections.abc import Buffer, Callable

from plyunit._constants import MAX_SPRITES
from plyunit.native import NativeArrayView, NativeBuffer, NativeFrameBuffer, load_fb
from plyunit.utils.rendering import (
    is_depth_sorted_layer,
    pass_name_hash,
    set_depth_sort_layers,
)

__all__ = (
    "FrameBuffer",
    "build_depth_runs",
    "build_runs",
    "is_depth_sorted_layer",
    "pass_name_hash",
    "resolve_uv",
    "runs_from_ordered",
    "set_depth_sort_layers",
)


def resolve_uv(
    source: tuple[float, float, float, float] | None,
    tex_w: float,
    tex_h: float,
) -> tuple[float, float, float, float]:
    """Source texels → UV. ``None`` → full (0, 0, 1, 1)."""
    tw = float(tex_w) or 1.0
    th = float(tex_h) or 1.0
    if source is None:
        return 0.0, 0.0, 1.0, 1.0
    sx, sy, sw, sh = (
        float(source[0]),
        float(source[1]),
        float(source[2]),
        float(source[3]),
    )
    return sx / tw, sy / th, (sx + sw) / tw, (sy + sh) / th


def _buffer_row_count(buf: Buffer, cols: int = 2) -> int:
    """Return the number of ``cols``-element rows in a Python ``Buffer``."""
    if hasattr(buf, "rows"):
        return int(buf.rows)  # type: ignore[attr-defined]
    with memoryview(buf) as mv:
        shape = mv.shape
        if shape is not None and mv.ndim == 2:
            if shape[1] != cols:
                raise ValueError(
                    f"expected buffer with {cols} columns, got shape {shape}"
                )
            return shape[0]
        if shape is not None and mv.ndim == 1 and mv.format != "B":
            return shape[0] // cols
        return mv.nbytes // (cols * 4)


def runs_from_ordered(tex_id: Buffer, count: int) -> NativeBuffer:
    """Runs from an already-ordered texture buffer: ``(n_runs, 3)`` i32."""
    return load_fb().runs_from_ordered(tex_id, count)


def build_runs(tex_id: Buffer, count: int) -> tuple[NativeBuffer, NativeBuffer]:
    """Stable sort by ``tex_id`` → ``(order, runs)``."""
    return load_fb().build_runs(tex_id, count)


def build_depth_runs(
    tex_id: Buffer,
    sort_key: Buffer,
    count: int,
) -> tuple[NativeBuffer, NativeBuffer]:
    """Stable sort by ``sort_key``, runs consecutive same texture."""
    return load_fb().build_depth_runs(tex_id, sort_key, count)


class FrameBuffer:
    """Preallocated native-owned SoA — written in place at submit time."""

    __slots__ = ("_native", "_on_full", "capacity")

    def __init__(self, capacity: int = MAX_SPRITES) -> None:
        if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity <= 0:
            raise ValueError("capacity must be a positive integer")
        self.capacity = capacity
        self._native: NativeFrameBuffer = load_fb().NativeFrameBuffer(capacity)
        self._on_full: Callable[[], None] | None = None

    @property
    def native(self) -> NativeFrameBuffer:
        """Underlying Rust ``NativeFrameBuffer`` handle."""
        return self._native

    @property
    def count(self) -> int:
        return self._native.count

    @count.setter
    def count(self, value: int) -> None:
        self._native.count = value

    @property
    def pos_xy(self) -> NativeArrayView[tuple[float, float]]:
        return self._native.pos_xy

    @property
    def size_wh(self) -> NativeArrayView[tuple[float, float]]:
        return self._native.size_wh

    @property
    def origin_xy(self) -> NativeArrayView[tuple[float, float]]:
        return self._native.origin_xy

    @property
    def rotation_deg(self) -> NativeArrayView[float]:
        return self._native.rotation_deg

    @property
    def rgba(self) -> NativeArrayView[tuple[int, int, int, int]]:
        return self._native.rgba

    @property
    def uv_rect(self) -> NativeArrayView[tuple[float, float, float, float]]:
        return self._native.uv_rect

    @property
    def tex_id(self) -> NativeArrayView[int]:
        return self._native.tex_id

    @property
    def sort_key(self) -> NativeArrayView[float]:
        return self._native.sort_key

    @property
    def layer(self) -> NativeArrayView[int]:
        return self._native.layer

    @property
    def state_id(self) -> NativeArrayView[int]:
        return self._native.state_id

    @property
    def pass_hash(self) -> NativeArrayView[int]:
        return self._native.pass_hash

    @property
    def submit_index(self) -> NativeArrayView[int]:
        return self._native.submit_index

    @property
    def depth_sorted(self) -> NativeArrayView[bool]:
        return self._native.depth_sorted

    @property
    def screen_space(self) -> NativeArrayView[bool]:
        return self._native.screen_space

    def set_on_full(self, cb: Callable[[], None] | None) -> None:
        """Sets the force-flush callback fired when the buffer is full."""
        self._on_full = cb

    def reset(self) -> None:
        """Resets the sprite count to zero without freeing storage."""
        self._native.reset()

    def remaining(self) -> int:
        """Returns the number of free sprite slots left."""
        return self._native.remaining()

    def _ensure_space(self, need: int = 1) -> None:
        if self._native.count + need <= self.capacity:
            return
        if self._on_full is not None and self._native.count > 0:
            self._on_full()
        if self._native.count + need > self.capacity:
            raise RuntimeError(
                f"FrameBuffer full ({self.capacity}); force-flush did not free space"
            )

    def append(
        self,
        *,
        pos: tuple[float, float],
        size: tuple[float, float],
        origin: tuple[float, float],
        rotation: float,
        rgba: tuple[int, int, int, int],
        uv: tuple[float, float, float, float],
        tex_id: int,
        sort_key: float,
        layer: int,
        state_id: int,
        pass_hash: int,
        submit_index: int,
        depth_sorted: bool,
        screen_space: bool,
    ) -> int:
        """Appends a single sprite directly into Rust SoA storage."""
        self._ensure_space(1)
        return self._native.append(
            pos[0],
            pos[1],
            size[0],
            size[1],
            origin[0],
            origin[1],
            rotation,
            rgba[0],
            rgba[1],
            rgba[2],
            rgba[3],
            uv[0],
            uv[1],
            uv[2],
            uv[3],
            tex_id,
            sort_key,
            layer,
            state_id,
            pass_hash,
            submit_index,
            depth_sorted,
            screen_space,
        )

    def append_batch(
        self,
        *,
        pos_xy: Buffer,
        n_sprites: int | None = None,
        size_wh: Buffer | tuple[float, float],
        origin_xy: tuple[float, float],
        rotation: float,
        rgba: tuple[int, int, int, int],
        uv: tuple[float, float, float, float],
        tex_id: int,
        sort_key: float,
        layer: int,
        state_id: int,
        pass_hash: int,
        submit_index_start: int,
        depth_sorted: bool,
        screen_space: bool,
    ) -> int:
        """Appends many sprites from any Python ``Buffer``.

        Contiguous ``float32`` buffers take the zero-copy read path; other
        numeric dtypes or strided views are converted automatically.
        """
        n_total = n_sprites if n_sprites is not None else _buffer_row_count(pos_xy, 2)
        if n_total <= 0:
            return 0

        if isinstance(size_wh, tuple):
            sw_buf: Buffer | None = None
            sw_w = float(size_wh[0])
            sw_h = float(size_wh[1])
        else:
            sw_buf = size_wh
            sw_w = 0.0
            sw_h = 0.0

        ox, oy = float(origin_xy[0]), float(origin_xy[1])
        r, g, b, a = rgba
        u0, v0, u1, v1 = uv
        written = 0
        offset = 0
        while offset < n_total:
            space = self.remaining()
            if space <= 0:
                self._ensure_space(1)
                space = self.remaining()
            chunk = min(n_total - offset, space)
            got = self._native.append_batch(
                pos_xy,
                offset,
                chunk,
                sw_buf,
                sw_w,
                sw_h,
                ox,
                oy,
                float(rotation),
                r,
                g,
                b,
                a,
                u0,
                v0,
                u1,
                v1,
                tex_id,
                sort_key,
                layer,
                state_id,
                pass_hash,
                submit_index_start + written,
                depth_sorted,
                screen_space,
            )
            written += got
            offset += got
            if offset < n_total and self.remaining() == 0:
                self._ensure_space(1)
        return written

    def append_shaped_text(
        self,
        *,
        offsets_xy: Buffer,
        sizes_wh: Buffer,
        uv_rects: Buffer,
        n_glyphs: int,
        pos: tuple[float, float],
        origin: tuple[float, float],
        rotation: float,
        rgba: tuple[int, int, int, int],
        tex_id: int,
        sort_key: float,
        layer: int,
        state_id: int,
        pass_hash: int,
        submit_index_start: int,
        depth_sorted: bool,
        screen_space: bool,
    ) -> int:
        """Transforms and appends shaped glyph quads directly in Rust."""
        if n_glyphs <= 0:
            return 0
        px, py = float(pos[0]), float(pos[1])
        ox, oy = float(origin[0]), float(origin[1])
        r, g, b, a = rgba
        written = 0
        offset = 0
        while offset < n_glyphs:
            space = self.remaining()
            if space <= 0:
                self._ensure_space(1)
                space = self.remaining()
            chunk = min(n_glyphs - offset, space)
            got = self._native.append_shaped_text(
                offsets_xy,
                sizes_wh,
                uv_rects,
                offset,
                chunk,
                px,
                py,
                ox,
                oy,
                float(rotation),
                r,
                g,
                b,
                a,
                tex_id,
                sort_key,
                layer,
                state_id,
                pass_hash,
                submit_index_start + written,
                depth_sorted,
                screen_space,
            )
            written += got
            offset += got
            if offset < n_glyphs and self.remaining() == 0:
                self._ensure_space(1)
        return written

    def append_nine_patch(
        self,
        *,
        pos: tuple[float, float],
        dest_size: tuple[float, float],
        origin: tuple[float, float],
        rotation: float,
        uv: tuple[float, float, float, float],
        tex_size: tuple[float, float],
        borders: tuple[float, float, float, float],
        layout_code: int,
        rgba: tuple[int, int, int, int],
        tex_id: int,
        sort_key: float,
        layer: int,
        state_id: int,
        pass_hash: int,
        submit_index_start: int,
        depth_sorted: bool,
        screen_space: bool,
    ) -> int:
        """Expands a nine-patch or three-patch directly into Rust SoA storage."""
        if layout_code not in (0, 1, 2):
            raise ValueError(
                f"invalid nine-patch layout_code {layout_code}; expected 0, 1, or 2"
            )
        dw, dh = float(dest_size[0]), float(dest_size[1])
        tw, th = float(tex_size[0]), float(tex_size[1])
        if dw <= 0.0 or dh <= 0.0 or tw <= 0.0 or th <= 0.0:
            return 0
        max_quads = 9 if layout_code == 0 else 3
        self._ensure_space(max_quads)
        append_fn = getattr(self._native, "append_nine_patch", None)
        if append_fn is None:
            raise RuntimeError(
                "NativeFrameBuffer.append_nine_patch is not built into "
                "plyunit._native.pyd (no pure-Python fallback). Rebuild inside WSL "
                "Debian:\n"
                "  ./scripts/build_native_wsl.sh --rapier"
            )
        return append_fn(
            float(pos[0]),
            float(pos[1]),
            dw,
            dh,
            float(origin[0]),
            float(origin[1]),
            float(rotation),
            float(uv[0]),
            float(uv[1]),
            float(uv[2]),
            float(uv[3]),
            tw,
            th,
            float(borders[0]),
            float(borders[1]),
            float(borders[2]),
            float(borders[3]),
            int(layout_code),
            int(rgba[0]),
            int(rgba[1]),
            int(rgba[2]),
            int(rgba[3]),
            int(tex_id),
            float(sort_key),
            int(layer),
            int(state_id),
            int(pass_hash),
            int(submit_index_start),
            bool(depth_sorted),
            bool(screen_space),
        )
