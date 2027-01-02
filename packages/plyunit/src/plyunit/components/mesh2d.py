"""``Mesh2D``: indexed/strip 2D mesh component via ``plyunit._native.mesh``."""

from __future__ import annotations

import array
import math
from collections.abc import Buffer, Sequence
from typing import TYPE_CHECKING, Literal

from plyunit.core.components import Component
from plyunit.core.types import ColorType, RectType, Vec2Type
from plyunit.native import NativeMeshGeometry, load_buffer, load_mesh
from plyunit.utils.math import finite_float

if TYPE_CHECKING:
    from plyunit.handler import Texture2D
    from plyunit.rendering.render_context import RenderContext
    from plyunit.rendering.renderer import Renderer

__all__ = ("Mesh2D", "MeshPrimitive")

type MeshPrimitive = Literal["triangles", "triangle_strip"]

_PRIM_CODES: dict[str, int] = {"triangles": 0, "triangle_strip": 1}


def _pack_vec2(data: Sequence[Vec2Type] | Buffer, label: str) -> tuple[Buffer, int]:
    if isinstance(data, (bytes, bytearray)):
        raise TypeError(
            f"{label} must be a sequence of (x, y) pairs or a non-bytes buffer"
        )
    if isinstance(data, Buffer):
        buf = load_buffer().NativeBuffer.from_buffer("f32", data)
        if buf.ndim == 2:
            if buf.cols != 2:
                raise ValueError(f"{label} buffer must have 2 columns, got {buf.cols}")
            return buf, buf.rows
        if buf.size % 2 != 0:
            raise ValueError(f"flat {label} buffer length must be even")
        return buf, buf.size // 2
    arr = array.array("f")
    for x, y in data:
        arr.append(finite_float(x, f"{label}[0]"))
        arr.append(finite_float(y, f"{label}[1]"))
    return arr, len(arr) // 2


def _pack_colors(data: Sequence[ColorType] | Buffer) -> tuple[Buffer, int]:
    if isinstance(data, (bytes, bytearray)):
        raise TypeError(
            "colors must be a sequence of RGBA tuples or a non-bytes buffer"
        )
    if isinstance(data, Buffer):
        buf = load_buffer().NativeBuffer.from_buffer("u8", data)
        if buf.ndim == 2:
            if buf.cols != 4:
                raise ValueError(f"colors buffer must have 4 columns, got {buf.cols}")
            return buf, buf.rows
        if buf.size % 4 != 0:
            raise ValueError("flat colors buffer length must be divisible by 4")
        return buf, buf.size // 4
    arr = array.array("B")
    for r, g, b, a in data:
        arr.extend((int(r), int(g), int(b), int(a)))
    return arr, len(arr) // 4


def _pack_indices(data: Sequence[int] | Buffer) -> tuple[Buffer, int]:
    if isinstance(data, Buffer) and not isinstance(data, (bytes, bytearray)):
        buf = load_buffer().NativeBuffer.from_buffer("i32", data)
        if buf.ndim == 2:
            return buf, buf.rows * buf.cols
        return buf, buf.size
    arr = array.array("i", (int(i) for i in data))
    return arr, len(arr)


class Mesh2D(Component):
    """Component rendering arbitrary 2D geometry through ``plyunit._native.mesh``."""

    renders = True
    render_kind = "mesh"

    def __init__(
        self,
        *,
        positions: Sequence[Vec2Type] | Buffer,
        uvs: Sequence[Vec2Type] | Buffer | None = None,
        colors: Sequence[ColorType] | Buffer | None = None,
        indices: Sequence[int] | Buffer | None = None,
        primitive: MeshPrimitive = "triangles",
        asset_id: str | None = None,
        texture: Texture2D | None = None,
        tint: ColorType = (255, 255, 255, 255),
        pivot: Vec2Type = (0.0, 0.0),
        visible: bool = True,
        use_interpolation: bool = True,
        layer: int | None = None,
        z_index: int | None = None,
        name: str | None = None,
    ) -> None:
        super().__init__(name=name)
        if primitive not in _PRIM_CODES:
            raise ValueError(f"invalid mesh primitive {primitive!r}")
        if asset_id is not None and texture is not None:
            raise ValueError("Provide either asset_id or texture, not both")
        if asset_id is not None and not asset_id.strip():
            raise ValueError("asset_id must be a non-empty string")
        self.primitive: MeshPrimitive = primitive
        self._asset_id: str | None = asset_id
        self._texture: Texture2D | None = texture
        self.tint: ColorType = tint
        self.pivot: Vec2Type = pivot
        self.visible: bool = bool(visible)
        self.use_interpolation: bool = bool(use_interpolation)
        self.layer: int | None = layer
        self.z_index: int | None = z_index
        self._geometry: NativeMeshGeometry | None = None
        self.set_mesh(positions=positions, uvs=uvs, colors=colors, indices=indices)

    @property
    def vertex_count(self) -> int:
        return self._geometry.vertex_count if self._geometry is not None else 0

    @property
    def index_count(self) -> int:
        return self._geometry.index_count if self._geometry is not None else 0

    @property
    def geometry(self) -> NativeMeshGeometry:
        assert self._geometry is not None
        return self._geometry

    def set_mesh(
        self,
        *,
        positions: Sequence[Vec2Type] | Buffer,
        uvs: Sequence[Vec2Type] | Buffer | None = None,
        colors: Sequence[ColorType] | Buffer | None = None,
        indices: Sequence[int] | Buffer | None = None,
    ) -> None:
        pos_buf, v_count = _pack_vec2(positions, "positions")
        uv_buf: Buffer | None = None
        if uvs is not None:
            uv_buf, uv_count = _pack_vec2(uvs, "uvs")
            if uv_count != v_count:
                raise ValueError(
                    f"uvs count {uv_count} does not match vertex_count {v_count}"
                )
        col_buf: Buffer | None = None
        if colors is not None:
            col_buf, col_count = _pack_colors(colors)
            if col_count != v_count:
                raise ValueError(
                    f"colors count {col_count} does not match vertex_count {v_count}"
                )
        idx_buf: Buffer | None = None
        idx_count = 0
        if indices is not None:
            idx_buf, idx_count = _pack_indices(indices)

        prim_code = _PRIM_CODES[self.primitive]
        if self._geometry is None:
            self._geometry = load_mesh().NativeMeshGeometry(
                pos_buf,
                v_count,
                uvs=uv_buf,
                colors=col_buf,
                indices=idx_buf,
                index_count=idx_count,
                primitive=prim_code,
            )
        else:
            self._geometry.set_mesh(
                pos_buf,
                v_count,
                uvs=uv_buf,
                colors=col_buf,
                indices=idx_buf,
                index_count=idx_count,
                primitive=prim_code,
            )

    def update_positions(self, positions: Sequence[Vec2Type] | Buffer) -> None:
        assert self._geometry is not None
        pos_buf, v_count = _pack_vec2(positions, "positions")
        self._geometry.update_positions(pos_buf, v_count)

    def set_texture(
        self,
        *,
        asset_id: str | None = None,
        texture: Texture2D | None = None,
    ) -> None:
        if asset_id is not None and texture is not None:
            raise ValueError("Provide either asset_id or texture, not both")
        if asset_id is not None:
            if not asset_id.strip():
                raise ValueError("asset_id must be a non-empty string")
            self._asset_id = asset_id
            self._texture = None
        elif texture is not None:
            self._texture = texture
            self._asset_id = None
        else:
            self._asset_id = None
            self._texture = None

    def _resolve_texture(self) -> Texture2D | None:
        if self._asset_id is not None:
            return self.unit.one("@Assets").get_asset(self._asset_id)
        return self._texture

    def get_render_bounds(self) -> RectType | None:
        if (
            self.unit is None
            or not self.visible
            or self._geometry is None
            or self._geometry.bounds is None
        ):
            return None
        min_x, min_y, max_x, max_y = self._geometry.bounds
        tf = (
            self.unit.world_transform_lerp()
            if self.use_interpolation and self.unit is not None
            else self.unit.transform.world
        )
        ox, oy = self.pivot
        sx, sy = tf.scale
        px, py = tf.position
        corners = (
            ((min_x - ox) * sx, (min_y - oy) * sy),
            ((max_x - ox) * sx, (min_y - oy) * sy),
            ((max_x - ox) * sx, (max_y - oy) * sy),
            ((min_x - ox) * sx, (max_y - oy) * sy),
        )
        if tf.rotation != 0.0:
            rad = math.radians(tf.rotation)
            cos_r = math.cos(rad)
            sin_r = math.sin(rad)
            xs = [cx * cos_r - cy * sin_r + px for cx, cy in corners]
            ys = [cx * sin_r + cy * cos_r + py for cx, cy in corners]
        else:
            xs = [cx + px for cx, _ in corners]
            ys = [cy + py for _, cy in corners]
        bx = min(xs)
        by = min(ys)
        return (bx, by, max(xs) - bx, max(ys) - by)

    def render_submit(
        self, renderer: Renderer, context: RenderContext | None = None
    ) -> None:
        if (
            self.unit is None
            or not self.visible
            or self._geometry is None
            or self._geometry.vertex_count == 0
        ):
            return
        if context is not None and context.render_transform is not None:
            tf = context.render_transform
        elif self.use_interpolation and self.unit is not None:
            tf = self.unit.world_transform_lerp()
        else:
            tf = self.unit.transform.world

        layer = self.layer if self.layer is not None else self.unit.layer
        z = self.z_index if self.z_index is not None else self.unit.z_index
        pass_name = context.pass_name if context is not None else self.unit.pass_name
        state_id = context.state_id if context is not None else None
        y_sort = context.y_sort if context is not None else False
        y_sort_origin = context.y_sort_origin if context is not None else 0.0
        screen_space = (
            context.screen_space if context is not None else self.unit.screen_space
        )
        renderer.render_mesh(
            self._geometry,
            pass_name=pass_name,
            pos=tf.position,
            origin=self.pivot,
            scale=tf.scale,
            rotation=tf.rotation,
            tint=self.tint,
            texture=self._resolve_texture(),
            z=z,
            layer=layer,
            state_id=state_id,
            y_sort=y_sort,
            y_sort_origin=y_sort_origin,
            screen_space=screen_space,
        )
