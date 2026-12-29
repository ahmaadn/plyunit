"""Main plyunit renderer module managing the pass-based render pipeline."""

from __future__ import annotations

import time
from collections.abc import Buffer, Callable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from plyunit._constants import MAX_SPRITES, Y_SORT_LAYERS
from plyunit.core.types import ColorType, NPatchInfo, RectType, Vec2Type
from plyunit.core.units.service_unit import ServiceUnit
from plyunit.native import NativeBuffer, NativeMeshGeometry, load_buffer
from plyunit.utils.math import aabb_intersection
from plyunit.utils.rendering import (
    is_depth_sorted_layer,
    pass_name_hash,
)

from .enum import BlendMode, RenderKind
from .frame_buffer import (
    FrameBuffer,
    _buffer_row_count,
    resolve_uv,
)
from .render_state import (
    DEFAULT_RENDER_STATE,
    RenderContext,
    RenderPass,
    RenderStateCache,
)

if TYPE_CHECKING:
    from plyunit.components.transform import Transform2D
    from plyunit.handler import Font, RenderTexture, Shader, Texture2D
    from plyunit.nodes.camera2d import Camera2D
    from plyunit.rendering.canvas import Canvas2D
    from plyunit.rendering.mesh_backend import MeshBackend
    from plyunit.rendering.ubr import FrameArray, UnifiedBufferBatch
    from plyunit.services.text._models import ShapedText

__all__ = ("CustomItem", "MeshItem", "RenderItem", "Renderer", "TextItem")

_NPATCH_LAYOUT_CODES: dict[str, int] = {
    "nine_patch": 0,
    "three_patch_vertical": 1,
    "three_patch_horizontal": 2,
}


@dataclass(slots=True)
class TextItem:
    """Text payload; ``payload`` holds kwargs for ``canvas.draw_text``."""

    payload: dict[str, Any]


@dataclass(slots=True)
class CustomItem:
    """Custom draw call payload; ``draw_func`` is invoked at flush time."""

    draw_func: Callable[[Canvas2D], None]


@dataclass(slots=True)
class MeshItem:
    """Native 2D mesh draw call payload executed via :class:`MeshBackend`."""

    geometry: NativeMeshGeometry
    pos: Vec2Type
    origin: Vec2Type
    scale: Vec2Type
    rotation: float
    tint: ColorType
    texture: Texture2D | None


@dataclass(slots=True)
class RenderItem:
    """A single non-sprite entry in the renderer queue."""

    kind: RenderKind
    payload: TextItem | CustomItem | MeshItem
    pass_name: str
    layer: int
    sort_key: float
    submit_index: int
    state_id: int
    screen_space: bool

    @property
    def batch_key(self) -> tuple[str, int, int, RenderKind]:
        """Grouping key used to batch compatible render items together."""
        return (self.pass_name, self.layer, self.state_id, self.kind)


class Renderer(ServiceUnit):
    """Typed, pass-based renderer facade for plyunit.

    Sprites go through the FrameBuffer SoA + native UBR. Non-sprites go
    through the ``RenderItem`` queue.

    Attributes:
        canvas: Backend canvas for primitives/text/custom.
        state_cache: Render state cache (scissor/blend/shader).
        profile_enabled: Per-frame profiling.
        frame_profile: Statistics for the frame in progress.
        last_frame_profile: Statistics of the finished frame.
    """

    def __init__(
        self,
        canvas: Canvas2D,
        *,
        ubr: UnifiedBufferBatch | None = None,
        mesh_backend: MeshBackend | None = None,
        frame_buffer: FrameBuffer | None = None,
        max_sprites: int = MAX_SPRITES,
    ) -> None:
        """Initializes the renderer with a canvas + UBR.

        Args:
            canvas: Immediate drawing surface (``Canvas2D``).
            ubr: Native sprite batch (``UnifiedBufferBatch``),
                injected by the composition root.
            frame_buffer: SoA frame buffer; created new when ``None``.
            max_sprites: FrameBuffer / UBR capacity.

        Raises:
            RuntimeError: If ``ubr`` is not provided.
        """
        super().__init__(name="Renderer", tags={"service", "renderer"})
        self.canvas = canvas
        self.state_cache = RenderStateCache()
        if ubr is None:
            raise RuntimeError(
                "Renderer requires a UnifiedBufferBatch "
                "(Renderer(ubr=...)); native sprite rendering has no Python fallback."
            )
        self._ubr = ubr
        self._mesh_backend: MeshBackend | None = mesh_backend
        self._frame_buffer = frame_buffer or FrameBuffer(capacity=max_sprites)
        self._frame_buffer.set_on_full(self._force_flush_sprites)
        self._last_active_state = 0

        self._items: list[RenderItem] = []
        self._render_passes: dict[str, RenderPass] = {}
        self._next_submit_index = 0
        self._is_rendering = False
        self.profile_enabled = False
        self.frame_profile: dict[str, float] = {}
        self.last_frame_profile: dict[str, float] = {}

        # GPU setup must happen only after the host creates its graphics context.
        self._max_sprites = max_sprites
        self._ubr_init = False
        self._shutdown = False
        self.reset_frame()

    def init(self) -> None:
        """Initialize UBR resources after the graphics context exists."""
        if self._ubr_init:
            return
        if self._shutdown:
            raise RuntimeError("Cannot initialize a renderer after shutdown")
        self._ubr.init(self._max_sprites)
        if self._mesh_backend is not None:
            self._mesh_backend.init()
        self._ubr_init = True

    def reset_frame(self) -> None:
        """Begins a frame: resets the FrameBuffer, non-sprite queue, and state."""
        self._items.clear()
        self._frame_buffer.reset()
        self._next_submit_index = 0
        self._last_active_state = 0
        self.state_cache.clear()
        if self.profile_enabled:
            self.frame_profile = {
                "render_sort_ms": 0.0,
                "render_flush_ms": 0.0,
                "render_total_ms": 0.0,
                "render_item_count": 0.0,
                "custom_item_count": 0.0,
                "sprite_count": 0.0,
                "sprite_batch_count": 0.0,
                "texture_run_count": 0.0,
                "draw_call_count": 0.0,
            }

    def shutdown(self) -> None:
        """Frees the queue and UBR exactly once before the window closes."""
        if self._shutdown:
            return
        self._shutdown = True
        self._items.clear()
        self._frame_buffer.reset()
        self._next_submit_index = 0
        if self._mesh_backend is not None:
            self._mesh_backend.shutdown()
        self._ubr.shutdown()
        self._ubr_init = False

    def intern_state(
        self,
        *,
        scissor: RectType | None = None,
        blend_mode: BlendMode | int = BlendMode.ALPHA,
        shader: Shader | None = None,
    ) -> int:
        """Interns a render state combination and returns its unique id.

        Args:
            scissor: Optional scissor rect.
            blend_mode: Blend mode (``BlendMode`` or int).
            shader: Optional shader to enable.

        Returns:
            int: The interned state id, reusable by subsequent items
            with identical state.
        """
        return self.state_cache.intern(
            scissor=scissor, blend_mode=blend_mode, shader=shader
        )

    def context_for_node(
        self,
        *,
        pass_name: str,
        layer: int,
        z: float,
        scissor: RectType | None,
        blend_mode: BlendMode | int,
        shader: Shader | None,
        y_sort: bool,
        y_sort_origin: float,
        screen_space: bool = False,
        world_transform: Transform2D | None = None,
        render_transform: Transform2D | None = None,
    ) -> RenderContext:
        """Builds a complete ``RenderContext`` for a scene node."""
        state_id = self.intern_state(
            scissor=scissor, blend_mode=blend_mode, shader=shader
        )
        return RenderContext(
            pass_name=pass_name,
            layer=layer,
            z=z,
            screen_space=screen_space,
            scissor=scissor,
            blend_mode=BlendMode(blend_mode),
            shader=shader,
            state_id=state_id,
            y_sort=y_sort,
            y_sort_origin=float(y_sort_origin),
            world_transform=world_transform,
            render_transform=render_transform,
        )

    def ensure_not_flushing(self) -> None:
        """Raise ``RuntimeError`` if called while ``flush_all`` is active."""
        if self._is_rendering:
            raise RuntimeError("cannot submit to renderer during flush_all")

    def _queue_item(
        self,
        *,
        kind: RenderKind,
        payload: TextItem | CustomItem | MeshItem,
        z: float,
        layer: int,
        pass_name: str,
        scissor: RectType | None = None,
        blend_mode: BlendMode | int = BlendMode.ALPHA,
        shader: Shader | None = None,
        state_id: int | None = None,
        y_sort: bool = False,
        y_sort_origin: float = 0.0,
        screen_space: bool = False,
    ) -> None:
        """Internal: enqueues an item into this frame's render queue."""
        self.ensure_not_flushing()

        layer_int = layer
        item_pass = pass_name
        item_screen_space = screen_space
        item_state_id = state_id
        if item_state_id is None:
            item_state_id = self.intern_state(
                scissor=scissor, blend_mode=blend_mode, shader=shader
            )
        use_y_sort = y_sort or layer_int in Y_SORT_LAYERS
        sort_key = float(y_sort_origin if use_y_sort else z)
        self._items.append(
            RenderItem(
                kind=kind,
                payload=payload,
                pass_name=item_pass,
                layer=layer_int,
                sort_key=sort_key,
                submit_index=self._next_submit_index,
                state_id=item_state_id,
                screen_space=item_screen_space,
            )
        )
        self._next_submit_index += 1
        if self.profile_enabled:
            self.frame_profile["render_item_count"] = (
                self.frame_profile.get("render_item_count", 0.0) + 1.0
            )
            if kind is RenderKind.CUSTOM:
                self.frame_profile["custom_item_count"] = (
                    self.frame_profile.get("custom_item_count", 0.0) + 1.0
                )

    def render_sprite(
        self,
        *,
        texture: Texture2D | None,
        pass_name: str,
        z: float = 0.0,
        layer: int = 0,
        pos: Vec2Type = (0.0, 0.0),
        source: RectType | None = None,
        dest: RectType | None = None,
        origin: Vec2Type = (0.0, 0.0),
        rotation: float = 0.0,
        scale: float = 1.0,
        tint: ColorType = (255, 255, 255, 255),
        scissor: RectType | None = None,
        blend_mode: BlendMode | int = BlendMode.ALPHA,
        shader: Shader | None = None,
        state_id: int | None = None,
        y_sort: bool = False,
        y_sort_origin: float = 0.0,
        screen_space: bool = False,
    ) -> None:
        """Writes a single sprite in place into the FrameBuffer (UBR).

        UV is resolved here; expand/upload/draw happens at flush via
        ``ubr_submit_frame``. A ``None`` ``texture`` is ignored.

        Args:
            texture: Borrowed texture or region handle; ``None`` is ignored.
            z: Z value for ordering.
            layer: Render layer.
            pos: Sprite position in world space.
            source: Absolute source texels on the owning texture. ``None``
                uses the handle's ``source_rect``, including atlas regions.
            dest: Destination rect; when ``None`` uses ``pos`` + size.
            origin: Pivot point for rotation/scale.
            rotation: Rotation in degrees.
            scale: Scale factor.
            tint: RGBA tint color.
            pass_name: Target pass name.
            scissor: Optional scissor rect.
            blend_mode: Blend mode to use.
            shader: Optional shader.
            state_id: Already-interned state id.
            y_sort: Force Y-sort for this sprite.
            y_sort_origin: Y-sort reference axis.
            screen_space: Force screen-space for this sprite.
        """
        if texture is None:
            return
        self.ensure_not_flushing()

        layer_int = layer
        use_y_sort = y_sort or layer_int in Y_SORT_LAYERS
        item_pass = pass_name
        item_screen_space = screen_space
        item_state_id = state_id
        if item_state_id is None:
            item_state_id = self.intern_state(
                scissor=scissor, blend_mode=blend_mode, shader=shader
            )
        sort_key = float(y_sort_origin if use_y_sort else z)

        tw = float(texture.width) or 1.0
        th = float(texture.height) or 1.0
        source = texture.source_rect if source is None else source
        if dest is not None:
            px, py = float(dest[0]), float(dest[1])
            dw, dh = float(dest[2]), float(dest[3])
        else:
            px, py = pos
            dw = abs(float(source[2])) * float(scale)
            dh = abs(float(source[3])) * float(scale)
        ox, oy = origin
        r, g, b, a = tint
        uv = resolve_uv(source, tw, th)
        idx = self._frame_buffer.append(
            pos=(px, py),
            size=(dw, dh),
            origin=(ox, oy),
            rotation=float(rotation),
            rgba=(r, g, b, a),
            uv=uv,
            tex_id=self._ubr.texture_id(texture),
            sort_key=sort_key,
            layer=layer_int,
            state_id=item_state_id,
            pass_hash=pass_name_hash(item_pass),
            submit_index=self._next_submit_index,
            depth_sorted=is_depth_sorted_layer(layer_int, use_y_sort),
            screen_space=item_screen_space,
        )
        self._next_submit_index += 1
        if idx < 0:
            return
        if self.profile_enabled:
            self.frame_profile["sprite_count"] = (
                self.frame_profile.get("sprite_count", 0.0) + 1.0
            )

    def render_batch(
        self,
        *,
        texture: Texture2D | None,
        pass_name: str,
        positions: Sequence[Vec2Type] | None = None,
        z: float = 0.0,
        layer: int = 0,
        source: RectType | None = None,
        origin: Vec2Type = (0.0, 0.0),
        rotation: float = 0.0,
        scale: float = 1.0,
        tint: ColorType = (255, 255, 255, 255),
        scissor: RectType | None = None,
        blend_mode: BlendMode | int = BlendMode.ALPHA,
        shader: Shader | None = None,
        state_id: int | None = None,
        y_sort: bool = False,
        y_sort_origin: float = 0.0,
        screen_space: bool = False,
        pos_xy: FrameArray | None = None,
    ) -> None:
        """Submit one texture or region at many positions using bulk SoA writes.

        Args:
            texture: Borrowed texture or region handle; ``None`` is ignored.
            positions: World positions; ignored when ``pos_xy`` is provided.
            z: Shared depth sort value.
            layer: Shared render layer.
            source: Absolute source texels; ``None`` uses ``texture.source_rect``.
            origin: Shared rotation pivot.
            rotation: Shared rotation in degrees.
            scale: Shared size multiplier.
            tint: Shared RGBA tuple.
            pass_name: Target pass name.
            scissor: Optional screen-space clip rectangle.
            blend_mode: Blend mode for the submission.
            shader: Opaque shader handle passed intact to the canvas.
            state_id: Previously interned state, if provided.
            y_sort: Force Y sorting for the batch.
            y_sort_origin: Shared Y-sort coordinate.
            screen_space: Override layer-derived screen-space behavior.
            pos_xy: Any ``(n, 2)`` Python ``Buffer`` (``NativeBuffer``, NumPy
                ``ndarray``, ``array.array``, ``memoryview``). Contiguous
                ``float32`` buffers use the zero-copy read path; other numeric
                dtypes or strided views are converted automatically.
        """
        if texture is None:
            return
        self.ensure_not_flushing()
        if pos_xy is None and (positions is None or len(positions) == 0):
            return

        layer_int = layer
        use_y_sort = y_sort or layer_int in Y_SORT_LAYERS
        item_pass = pass_name
        item_screen_space = screen_space
        item_state_id = state_id
        if item_state_id is None:
            item_state_id = self.intern_state(
                scissor=scissor, blend_mode=blend_mode, shader=shader
            )
        sort_key = float(y_sort_origin if use_y_sort else z)

        tw = float(texture.width) or 1.0
        th = float(texture.height) or 1.0
        source = texture.source_rect if source is None else source
        dw = abs(float(source[2])) * float(scale)
        dh = abs(float(source[3])) * float(scale)
        ox, oy = origin
        r, g, b, a = tint
        uv = resolve_uv(source, tw, th)

        if pos_xy is not None:
            arr: Buffer = pos_xy
            n_pos: int | None = None
        elif isinstance(positions, Buffer) and not isinstance(
            positions, (bytes, bytearray)
        ):
            arr = positions
            n_pos = None
        else:
            assert positions is not None
            arr = load_buffer().NativeBuffer.from_sequence("f32", positions, cols=2)
            n_pos = len(positions)

        written = self._frame_buffer.append_batch(
            pos_xy=arr,
            n_sprites=n_pos,
            size_wh=(dw, dh),
            origin_xy=(ox, oy),
            rotation=float(rotation),
            rgba=(r, g, b, a),
            uv=uv,
            tex_id=self._ubr.texture_id(texture),
            sort_key=sort_key,
            layer=layer_int,
            state_id=item_state_id,
            pass_hash=pass_name_hash(item_pass),
            submit_index_start=self._next_submit_index,
            depth_sorted=is_depth_sorted_layer(layer_int, use_y_sort),
            screen_space=item_screen_space,
        )
        self._next_submit_index += written
        if self.profile_enabled and written:
            self.frame_profile["sprite_count"] = self.frame_profile.get(
                "sprite_count", 0.0
            ) + float(written)
            self.frame_profile["sprite_batch_count"] = (
                self.frame_profile.get("sprite_batch_count", 0.0) + 1.0
            )

    def render_sprites(
        self,
        *,
        textures: Sequence[Texture2D | None] | None,
        pass_name: str,
        positions: Sequence[Vec2Type] | None = None,
        z: float = 0.0,
        layer: int = 0,
        sources: Sequence[RectType | None] | None = None,
        origins: Sequence[Vec2Type] | None = None,
        rotations: Sequence[float] | None = None,
        scales: Sequence[float] | None = None,
        tints: Sequence[ColorType] | None = None,
        scissor: RectType | None = None,
        blend_mode: BlendMode | int = BlendMode.ALPHA,
        shader: Shader | None = None,
        state_id: int | None = None,
        y_sort: bool = False,
        y_sort_origin: float = 0.0,
        screen_space: bool = False,
        pos_xy: FrameArray | None = None,
    ) -> None:
        """Submits N sprites (N distinct textures) at once to the FrameBuffer (UBR).

        The inverse of :meth:`render_batch` (one texture, many
        positions): ``render_sprites`` draws N distinct textures at N
        positions — e.g. textures baked via ``canvas.create_texture`` — without
        a per-sprite ``render_sprite`` loop. Render state (pass, layer,
        z, scissor, blend, shader) is interned once; only texture/UV/
        size/transform differ per sprite. ``None`` textures are ignored.

        Args:
            textures: Sequence of N textures; ``None`` entries are skipped.
            positions: Sequence of N positions ``(x, y)`` parallel to
                ``textures`` (shorter length truncates the batch).
            z: Z value for ordering (shared across the whole batch).
            layer: Render layer.
            sources: Optional absolute source rectangles. Omitted or ``None``
                entries use each handle's own ``source_rect``.
            origins: Sequence of N pivot points; ``None`` means (0, 0).
            rotations: Sequence of N rotations in degrees; ``None`` means 0.
            scales: Sequence of N scale factors; ``None`` means 1.
            tints: Sequence of N RGBA tint colors; ``None`` means white.
            pass_name: Target pass name.
            scissor: Optional scissor rect.
            blend_mode: Blend mode to use.
            shader: Optional shader.
            state_id: Already-interned state id.
            y_sort: Force Y-sort for this batch.
            y_sort_origin: Y-sort reference axis.
            screen_space: Force screen-space for this batch.
            pos_xy: Position fast path: any ``(n, 2)`` Python ``Buffer``
                (``NativeBuffer``, NumPy ``ndarray``, ``array.array``,
                ``memoryview``); replaces ``positions``.
        """
        if textures is None:
            return
        self.ensure_not_flushing()

        pos_source: Buffer | None = pos_xy
        if (
            pos_source is None
            and isinstance(positions, Buffer)
            and not isinstance(positions, (bytes, bytearray))
        ):
            pos_source = positions

        if pos_source is not None:
            n_pos_rows = _buffer_row_count(pos_source, 2)
            n = min(len(textures), n_pos_rows)
            if n <= 0:
                return
            pos_buf: NativeBuffer = (
                pos_source  # type: ignore[assignment]
                if hasattr(pos_source, "get_2d")
                else load_buffer().NativeBuffer.from_buffer("f32", pos_source, cols=2)
            )
        else:
            if positions is None or len(positions) == 0:
                return
            n = min(len(textures), len(positions))
            pos_buf = None  # type: ignore[assignment]
        if n <= 0:
            return

        layer_int = layer
        use_y_sort = y_sort or layer_int in Y_SORT_LAYERS
        item_pass = pass_name
        item_screen_space = screen_space
        item_state_id = (
            state_id
            if state_id is not None
            else self.intern_state(
                scissor=scissor, blend_mode=blend_mode, shader=shader
            )
        )
        sort_key = float(y_sort_origin if use_y_sort else z)
        p_hash = pass_name_hash(item_pass)
        sid = item_state_id
        depth = is_depth_sorted_layer(layer_int, use_y_sort)
        ss = item_screen_space

        fb = self._frame_buffer
        texture_id = self._ubr.texture_id
        written = 0
        for i in range(n):
            texture = textures[i]
            if texture is None:
                continue
            tw = float(texture.width) or 1.0
            th = float(texture.height) or 1.0
            source = sources[i] if sources is not None else None
            source = texture.source_rect if source is None else source
            if (
                source[0] == 0.0
                and source[1] == 0.0
                and source[2] == tw
                and source[3] == th
            ):
                uv = (0.0, 0.0, 1.0, 1.0)
                sw, sh = tw, th
            else:
                uv = resolve_uv(source, tw, th)
                sw = abs(float(source[2]))
                sh = abs(float(source[3]))
            scale = float(scales[i]) if scales is not None else 1.0
            ox, oy = origins[i] if origins is not None else (0.0, 0.0)
            rot = float(rotations[i]) if rotations is not None else 0.0
            rgba = tints[i] if tints is not None else (255, 255, 255, 255)
            if pos_source is not None:
                px, py = float(pos_buf.get_2d(i, 0)), float(pos_buf.get_2d(i, 1))
            else:
                assert positions is not None
                px, py = positions[i]
            fb.append(
                pos=(px, py),
                size=(sw * scale, sh * scale),
                origin=(ox, oy),
                rotation=rot,
                rgba=rgba,
                uv=uv,
                tex_id=texture_id(texture),
                sort_key=sort_key,
                layer=layer_int,
                state_id=sid,
                pass_hash=p_hash,
                submit_index=self._next_submit_index + written,
                depth_sorted=depth,
                screen_space=ss,
            )
            written += 1

        self._next_submit_index += written
        if self.profile_enabled and written:
            self.frame_profile["sprite_count"] = self.frame_profile.get(
                "sprite_count", 0.0
            ) + float(written)
            self.frame_profile["sprite_batch_count"] = (
                self.frame_profile.get("sprite_batch_count", 0.0) + 1.0
            )

    def render_text(
        self,
        *,
        text: str = "",
        pos: Vec2Type = (0.0, 0.0),
        font_size: float,
        pass_name: str,
        color: ColorType | None = None,
        font: Font | None = None,
        spacing: float | None = None,
        origin: Vec2Type | None = None,
        rotation: float = 0.0,
        codepoint: int | None = None,
        codepoints: Sequence[int] | None = None,
        z: float = 0.0,
        layer: int = 0,
        scissor: RectType | None = None,
        blend_mode: BlendMode | int = BlendMode.ALPHA,
        shader: Shader | None = None,
        state_id: int | None = None,
        y_sort: bool = False,
        y_sort_origin: float = 0.0,
        screen_space: bool = False,
    ) -> None:
        """Queue text for the canvas using an opaque font handle.

        Use ``render_shaped_text`` to submit precomputed glyph quads through
        the native sprite batch. This method preserves canvas text features
        without inspecting or unwrapping the font in the neutral renderer.

        Args:
            text: Text to draw.
            pos: World or screen-space text position.
            font_size: Requested font size in pixels.
            color: RGBA tuple, or ``None`` for the canvas default.
            font: Borrowed font handle, or ``None`` for the canvas default.
            spacing: Extra glyph spacing, or ``None`` for the canvas default.
            origin: Optional rotation pivot relative to the text position.
            rotation: Text rotation in degrees.
            codepoint: Optional single codepoint overriding ``text``.
            codepoints: Optional codepoint sequence overriding ``text``.
            z: Depth sort value.
            layer: Render layer.
            pass_name: Target pass name.
            scissor: Optional screen-space clip rectangle.
            blend_mode: Blend mode for the submission.
            shader: Opaque shader handle passed intact to the canvas.
            state_id: Previously interned state, if provided.
            y_sort: Force Y sorting for this item.
            y_sort_origin: Y-sort reference coordinate.
            screen_space: Override layer-derived screen-space behavior.
        """
        payload = TextItem({
            "text": text,
            "pos": pos,
            "font_size": font_size,
            "color": color,
            "font": font,
            "spacing": spacing,
            "origin": origin,
            "rotation": rotation,
            "codepoint": codepoint,
            "codepoints": codepoints,
        })
        self._queue_item(
            kind=RenderKind.TEXT,
            payload=payload,
            z=z,
            layer=layer,
            pass_name=pass_name,
            scissor=scissor,
            blend_mode=blend_mode,
            shader=shader,
            state_id=state_id,
            y_sort=y_sort,
            y_sort_origin=y_sort_origin,
            screen_space=screen_space,
        )

    def render_shaped_text(
        self,
        shaped: ShapedText,
        *,
        pos: Vec2Type,
        pass_name: str,
        color: ColorType = (255, 255, 255, 255),
        origin: Vec2Type = (0.0, 0.0),
        rotation: float = 0.0,
        z: float = 0.0,
        layer: int = 0,
        scissor: RectType | None = None,
        blend_mode: BlendMode | int = BlendMode.ALPHA,
        shader: Shader | None = None,
        state_id: int | None = None,
        screen_space: bool = False,
    ) -> None:
        """Submit shaped glyph quads through the native sprite batch.

        The batch adapter resolves the borrowed font-atlas handle once per
        submission. Positions and glyph quads remain vectorized; no per-glyph
        backend resource inspection occurs.

        Args:
            shaped: Cached glyph quads and their borrowed texture handle.
            pos: World or screen-space pen position.
            color: RGBA glyph tint.
            origin: Text pivot relative to the pen position.
            rotation: Rotation in degrees around the text pivot.
            z: Depth sort value.
            layer: Render layer.
            pass_name: Target pass name.
            scissor: Optional screen-space clip rectangle.
            blend_mode: Blend mode for the submission.
            shader: Opaque shader handle passed intact to the canvas.
            state_id: Previously interned state, if provided.
            screen_space: Override layer-derived screen-space behavior.
        """
        n = shaped.offsets_xy.rows
        if n == 0:
            return
        self.ensure_not_flushing()

        layer_int = layer
        item_state_id = (
            state_id
            if state_id is not None
            else self.intern_state(
                scissor=scissor, blend_mode=blend_mode, shader=shader
            )
        )
        written = self._frame_buffer.append_shaped_text(
            offsets_xy=shaped.offsets_xy,
            sizes_wh=shaped.sizes_wh,
            uv_rects=shaped.uv_rects,
            n_glyphs=n,
            pos=pos,
            origin=origin,
            rotation=float(rotation),
            rgba=color,
            tex_id=self._ubr.texture_id(shaped.texture),
            sort_key=float(z),
            layer=layer_int,
            state_id=item_state_id,
            pass_hash=pass_name_hash(pass_name),
            submit_index_start=self._next_submit_index,
            depth_sorted=is_depth_sorted_layer(layer_int, False),
            screen_space=screen_space,
        )
        self._next_submit_index += written
        if self.profile_enabled and written:
            self.frame_profile["sprite_count"] = self.frame_profile.get(
                "sprite_count", 0.0
            ) + float(written)

    def render_nine_patch(
        self,
        *,
        texture: Texture2D | None,
        npatch_info: NPatchInfo,
        dest_size: Vec2Type,
        pass_name: str,
        pos: Vec2Type = (0.0, 0.0),
        origin: Vec2Type = (0.0, 0.0),
        rotation: float = 0.0,
        tint: ColorType = (255, 255, 255, 255),
        z: float = 0.0,
        layer: int = 0,
        scissor: RectType | None = None,
        blend_mode: BlendMode | int = BlendMode.ALPHA,
        shader: Shader | None = None,
        state_id: int | None = None,
        y_sort: bool = False,
        y_sort_origin: float = 0.0,
        screen_space: bool = False,
    ) -> None:
        """Expand and write a 9-slice / 3-slice sprite directly into the FrameBuffer."""
        if texture is None:
            return
        self.ensure_not_flushing()
        dw, dh = float(dest_size[0]), float(dest_size[1])
        if dw <= 0.0 or dh <= 0.0:
            return
        layout_code = _NPATCH_LAYOUT_CODES.get(npatch_info.layout)
        if layout_code is None:
            raise ValueError(f"unsupported NPatchInfo layout {npatch_info.layout!r}")

        layer_int = layer
        use_y_sort = y_sort or layer_int in Y_SORT_LAYERS
        item_state_id = (
            state_id
            if state_id is not None
            else self.intern_state(
                scissor=scissor, blend_mode=blend_mode, shader=shader
            )
        )
        sort_key = float(y_sort_origin if use_y_sort else z)
        tw = float(texture.width) or 1.0
        th = float(texture.height) or 1.0
        uv = resolve_uv(npatch_info.source, tw, th)
        written = self._frame_buffer.append_nine_patch(
            pos=pos,
            dest_size=(dw, dh),
            origin=origin,
            rotation=float(rotation),
            uv=uv,
            tex_size=(tw, th),
            borders=(
                float(npatch_info.left),
                float(npatch_info.top),
                float(npatch_info.right),
                float(npatch_info.bottom),
            ),
            layout_code=layout_code,
            rgba=tint,
            tex_id=self._ubr.texture_id(texture),
            sort_key=sort_key,
            layer=layer_int,
            state_id=item_state_id,
            pass_hash=pass_name_hash(pass_name),
            submit_index_start=self._next_submit_index,
            depth_sorted=is_depth_sorted_layer(layer_int, use_y_sort),
            screen_space=screen_space,
        )
        self._next_submit_index += written
        if self.profile_enabled and written:
            self.frame_profile["sprite_count"] = self.frame_profile.get(
                "sprite_count", 0.0
            ) + float(written)

    def render_mesh(
        self,
        geometry: NativeMeshGeometry,
        *,
        pass_name: str,
        pos: Vec2Type = (0.0, 0.0),
        origin: Vec2Type = (0.0, 0.0),
        scale: Vec2Type = (1.0, 1.0),
        rotation: float = 0.0,
        tint: ColorType = (255, 255, 255, 255),
        texture: Texture2D | None = None,
        z: float = 0.0,
        layer: int = 0,
        scissor: RectType | None = None,
        blend_mode: BlendMode | int = BlendMode.ALPHA,
        shader: Shader | None = None,
        state_id: int | None = None,
        y_sort: bool = False,
        y_sort_origin: float = 0.0,
        screen_space: bool = False,
    ) -> None:
        """Queue a validated ``NativeMeshGeometry`` for native GL submission."""
        if geometry.vertex_count == 0:
            return
        self._queue_item(
            kind=RenderKind.MESH,
            payload=MeshItem(
                geometry=geometry,
                pos=pos,
                origin=origin,
                scale=scale,
                rotation=float(rotation),
                tint=tint,
                texture=texture,
            ),
            z=z,
            layer=layer,
            pass_name=pass_name,
            scissor=scissor,
            blend_mode=blend_mode,
            shader=shader,
            state_id=state_id,
            y_sort=y_sort,
            y_sort_origin=y_sort_origin,
            screen_space=screen_space,
        )

    def render_custom(
        self,
        *,
        draw_func: Callable[[Canvas2D], None],
        pass_name: str,
        z: float = 0.0,
        layer: int = 0,
        scissor: RectType | None = None,
        blend_mode: BlendMode | int = BlendMode.ALPHA,
        shader: Shader | None = None,
        state_id: int | None = None,
        y_sort: bool = False,
        y_sort_origin: float = 0.0,
        screen_space: bool = False,
    ) -> None:
        """Submits a custom drawing callback to the render queue.

        The callback is invoked when the related pass is flushed, with
        full access to the backend ``Canvas``.

        Args:
            draw_func: A ``(Canvas) -> None`` function performing
                drawing directly on the backend.
            z: Z value for ordering.
            layer: Render layer.
            pass_name: Target pass name.
            scissor: Optional scissor rectangle.
            blend_mode: Active blend mode.
            shader: Optional shader override.
            state_id: Optional pre-interned state ID.
            y_sort: Whether Y-sorting is enabled.
            y_sort_origin: Y origin used for Y-sorting.
            screen_space: Whether coordinates are in screen space.
        """
        self._queue_item(
            kind=RenderKind.CUSTOM,
            payload=CustomItem(draw_func),
            z=z,
            layer=layer,
            pass_name=pass_name,
            scissor=scissor,
            blend_mode=blend_mode,
            shader=shader,
            state_id=state_id,
            y_sort=y_sort,
            y_sort_origin=y_sort_origin,
            screen_space=screen_space,
        )

    @staticmethod
    def enable_y_sort_layer(layer: int, enabled: bool = True) -> None:
        """Enables/disables Y sorting for a given ``layer``.

        Args:
            layer: Layer index.
            enabled: True to add to the set; False to remove.
        """
        if enabled:
            Y_SORT_LAYERS.add(layer)
        else:
            Y_SORT_LAYERS.discard(layer)

    def create_pass(
        self,
        name: str,
        *,
        target: RenderTexture | None = None,
        camera: Camera2D | None = None,
        clear_color: ColorType | None = None,
        viewport_scissor: RectType | None = None,
        order: int = 0,
        min_layer: int | None = None,
        max_layer: int | None = None,
        screen_space: bool = False,
    ) -> RenderPass:
        """Creates and registers a new ``RenderPass``.

        Args:
            name: Unique pass name.
            target: Optional render texture the pass draws into.
            camera: Optional camera; ``None`` for screen-space.
            clear_color: Optional clear color.
            viewport_scissor: Optional viewport scissor rect.
            order: Pass execution order (ascending).
            min_layer: Minimum layer of items the pass accepts.
            max_layer: Maximum layer of items the pass accepts.
            screen_space: True for a pass without a camera.

        Returns:
            RenderPass: The newly created and registered pass object.
        """
        render_pass = RenderPass(
            name=name,
            target=target,
            camera=camera,
            clear_color=clear_color,
            viewport_scissor=viewport_scissor,
            order=order,
            min_layer=min_layer,
            max_layer=max_layer,
            screen_space=screen_space,
        )
        self._render_passes[name] = render_pass
        return render_pass

    def get_pass(self, name: str) -> RenderPass | None:
        """Retrieves a ``RenderPass`` by name.

        Args:
            name: Pass name.

        Returns:
            RenderPass | None: The matching pass, or ``None`` if not found.
        """
        return self._render_passes.get(name)

    def remove_pass(self, name: str) -> None:
        """Removes a pass by name.

        Args:
            name: Name of the pass to remove.
        """
        self._render_passes.pop(name, None)

    def flush_all(self, camera: Camera2D | None = None) -> None:
        """Flush every enabled render pass in order, then reset the frame.

        Convention: ``flush_all(camera=...)`` is the single owner of
        ``Camera2D.start_frame()`` / ``Camera2D.end_frame()`` — each pass
        begins and ends the camera internally (see ``_render_pass``). Callers
        must never call ``camera.start_frame()`` / ``camera.end_frame()``
        themselves, otherwise the camera is applied twice per frame.

        Args:
            camera: Active camera for non-screen-space passes without a custom
                camera (``None`` renders in screen space without camera transforms).
        """
        profile_start = time.perf_counter() if self.profile_enabled else 0.0
        effective_camera = camera
        if effective_camera is None:
            scene_mgr = self.one_or_none("@SceneManager", scope="global")
            if scene_mgr is not None:
                current_scene = getattr(scene_mgr, "current", None)
                if current_scene is not None:
                    effective_camera = getattr(current_scene, "active_camera", None)

        previous_pass_state: list[
            tuple[RenderPass, Camera2D | None, RectType | None]
        ] = []
        if effective_camera is not None:
            for render_pass in self._render_passes.values():
                if (
                    not render_pass.screen_space
                    and render_pass.target is None
                    and (
                        render_pass.camera is None
                        or render_pass.camera is effective_camera
                    )
                ):
                    previous_pass_state.append((
                        render_pass,
                        render_pass.camera,
                        render_pass.viewport_scissor,
                    ))
                    render_pass.camera = effective_camera
                    render_pass.viewport_scissor = getattr(
                        effective_camera, "viewport", None
                    )
        self._is_rendering = True
        try:
            for render_pass in sorted(
                self._render_passes.values(), key=lambda item: item.order
            ):
                if render_pass.enabled:
                    self._render_pass(render_pass)
            if effective_camera is not None and hasattr(
                effective_camera, "draw_letterbox"
            ):
                effective_camera.draw_letterbox()
        finally:
            for rp, prev_cam, prev_vp in previous_pass_state:
                rp.camera = prev_cam
                rp.viewport_scissor = prev_vp
            self._is_rendering = False
            if self.profile_enabled:
                self.frame_profile["render_total_ms"] = (
                    self.frame_profile.get("render_total_ms", 0.0)
                    + (time.perf_counter() - profile_start) * 1000.0
                )
                self.last_frame_profile = dict(self.frame_profile)

            # End Frame
            self._items.clear()
            self._frame_buffer.reset()
            self._next_submit_index = 0

    def flush(
        self, *, min_layer: int | None = None, max_layer: int | None = None
    ) -> None:
        """Flushes queued items and sprites within a layer range immediately.

        Renders a temporary pass covering ``min_layer``..``max_layer``,
        then removes the flushed items from the queue. Unlike
        :meth:`flush_all`, the frame is not reset.

        Args:
            min_layer: Minimum layer to flush (``None`` for no lower bound).
            max_layer: Maximum layer to flush (``None`` for no upper bound).
        """
        temp = RenderPass(
            name="__flush__", order=0, min_layer=min_layer, max_layer=max_layer
        )
        self._is_rendering = True
        try:
            self._render_pass(temp, pass_names=None)
            self._items = [
                item for item in self._items if not self._pass_accepts(temp, item)
            ]
        finally:
            self._is_rendering = False

    def _submit_prepared(self, use_direct: bool, n_sprites: int, n_runs: int) -> None:
        if n_sprites <= 0:
            return
        fb = self._frame_buffer
        if use_direct:
            self._ubr.submit_frame(
                pos_xy=fb.pos_xy,
                size_wh=fb.size_wh,
                origin_xy=fb.origin_xy,
                rotation_deg=fb.rotation_deg,
                rgba=fb.rgba,
                uv_rect=fb.uv_rect,
                run_starts=fb.native.g_run_starts,
                run_counts=fb.native.g_run_counts,
                run_tex_ids=fb.native.g_run_tex,
                n_sprites=n_sprites,
                n_runs=n_runs,
            )
        else:
            self._ubr.submit_frame(
                pos_xy=fb.native.g_pos,
                size_wh=fb.native.g_size,
                origin_xy=fb.native.g_origin,
                rotation_deg=fb.native.g_rot,
                rgba=fb.native.g_rgba,
                uv_rect=fb.native.g_uv,
                run_starts=fb.native.g_run_starts,
                run_counts=fb.native.g_run_counts,
                run_tex_ids=fb.native.g_run_tex,
                n_sprites=n_sprites,
                n_runs=n_runs,
            )
        if self.profile_enabled:
            self.frame_profile["texture_run_count"] = self.frame_profile.get(
                "texture_run_count", 0.0
            ) + float(n_runs)

    def _force_flush_sprites(self) -> None:
        """Force-flush full FrameBuffer mid-submit (capacity overflow)."""
        fb = self._frame_buffer
        if fb.count <= 0:
            return
        use_direct, n_sprites, n_runs = fb.native.prepare_flush_all()
        self._submit_prepared(use_direct, n_sprites, n_runs)
        fb.reset()
        if self.profile_enabled:
            self.frame_profile["force_flush_count"] = (
                self.frame_profile.get("force_flush_count", 0.0) + 1.0
            )

    def _render_pass(
        self, render_pass: RenderPass, pass_names: set[str] | None = None
    ) -> None:
        """Renders one pass: filters, sorts, then dispatches its items."""
        names = (
            {render_pass.name}
            if pass_names is None and render_pass.name != "__flush__"
            else pass_names
        )

        sort_start = time.perf_counter() if self.profile_enabled else 0.0
        items = [
            item
            for item in self._items
            if (names is None or item.pass_name in names)
            and self._pass_accepts(render_pass, item)
            and item.kind not in {RenderKind.SPRITE, RenderKind.SPRITE_BATCH}
        ]
        if items:
            items.sort(
                key=lambda item: (
                    render_pass.order,
                    item.layer,
                    item.sort_key,
                    item.state_id,
                    item.submit_index,
                )
            )

        hashes = (
            None
            if render_pass.name == "__flush__" or names is None
            else [pass_name_hash(p) for p in names]
        )
        sprite_count = self._frame_buffer.native.filter_pass(
            hashes, render_pass.min_layer, render_pass.max_layer
        )
        if self.profile_enabled:
            self.frame_profile["render_sort_ms"] = (
                self.frame_profile.get("render_sort_ms", 0.0)
                + (time.perf_counter() - sort_start) * 1000.0
            )

        if not items and sprite_count == 0:
            return

        flush_start = time.perf_counter() if self.profile_enabled else 0.0
        self._last_active_state = 0
        if render_pass.target is not None:
            self.canvas.begin_texture_mode(render_pass.target)
        camera_active = False
        viewport_active = False
        try:
            if render_pass.clear_color is not None:
                self.canvas.clear_background(render_pass.clear_color)
            if render_pass.camera is not None and not render_pass.screen_space:
                sync_fn = getattr(render_pass.camera, "_sync_host_surface", None)
                if sync_fn is not None:
                    sync_fn(render_pass.target)
                render_pass.camera.start_frame()
                camera_active = True
            if render_pass.viewport_scissor is not None:
                x, y, w, h = self._map_scissor_to_physical(
                    render_pass.viewport_scissor, render_pass.target
                )
                self.canvas.begin_scissor_mode(int(x), int(y), int(w), int(h))
                viewport_active = True

            if items:
                self._dispatch_merged(items, render_pass, viewport_active)
            elif sprite_count > 0:
                self._dispatch_sprites_fast(render_pass, viewport_active)
        finally:
            if self.profile_enabled:
                self.frame_profile["render_flush_ms"] = (
                    self.frame_profile.get("render_flush_ms", 0.0)
                    + (time.perf_counter() - flush_start) * 1000.0
                )
            self._reset_state(self._last_active_state, viewport_active)
            self._last_active_state = 0
            if camera_active and render_pass.camera is not None:
                render_pass.camera.end_frame()
            if render_pass.target is not None:
                self.canvas.end_texture_mode()
                window = self.one_or_none("@Window", scope="global")
                if window is not None and getattr(window, "is_virtual_active", False):
                    window.rebind_virtual_target()

    def _dispatch_sprites_fast(
        self,
        render_pass: RenderPass,
        viewport_active: bool,
    ) -> None:
        """Sprite-only flush: native Rust sort + state/layer grouping."""
        fb = self._frame_buffer
        groups = fb.native.plan_fast_dispatch()
        if not groups:
            return

        active_state = 0
        viewport = render_pass.viewport_scissor
        for state_id, start, end in groups:
            active_state = self._apply_state(
                active_state, state_id, viewport, viewport_active, render_pass.target
            )
            use_direct, n_sprites, n_runs = fb.native.prepare_flush_ordered_range(
                start, end
            )
            self._submit_prepared(use_direct, n_sprites, n_runs)
            if self.profile_enabled:
                self.frame_profile["draw_call_count"] = (
                    self.frame_profile.get("draw_call_count", 0.0) + 1.0
                )
                self.frame_profile["ubr_submit_count"] = (
                    self.frame_profile.get("ubr_submit_count", 0.0) + 1.0
                )
        self._last_active_state = active_state

    def _dispatch_merged(
        self,
        items: list[RenderItem],
        render_pass: RenderPass,
        viewport_active: bool,
    ) -> None:
        """Mixed sprite + primitive/text/custom — keep painter interleave."""
        fb = self._frame_buffer
        records: list[tuple[int, float, int, int, str, Any]] = [
            (layer, sk, sid, sidx, "s", i)
            for layer, sk, sid, sidx, i in fb.native.merged_sprite_records()
        ]
        for item in items:
            records.append((
                item.layer,
                item.sort_key,
                item.state_id,
                item.submit_index,
                "i",
                item,
            ))
        records.sort(key=lambda r: (r[0], r[1], r[2], r[3]))

        batch_buf = load_buffer().NativeBuffer.empty_resizable(
            "i32", cols=1, capacity=64
        )
        active_state = 0
        k = 0
        while k < len(records):
            kind = records[k][4]
            state_id = records[k][2]
            active_state = self._apply_state(
                active_state,
                state_id,
                render_pass.viewport_scissor,
                viewport_active,
                render_pass.target,
            )
            if kind == "s":
                layer0 = records[k][0]
                batch_buf.clear()
                j = k
                while (
                    j < len(records)
                    and records[j][4] == "s"
                    and records[j][2] == state_id
                    and records[j][0] == layer0
                ):
                    batch_buf.push_1(records[j][5])
                    j += 1
                use_direct, n_sprites, n_runs = fb.native.prepare_flush_indices(
                    batch_buf, j - k
                )
                self._submit_prepared(use_direct, n_sprites, n_runs)
                if self.profile_enabled:
                    self.frame_profile["draw_call_count"] = (
                        self.frame_profile.get("draw_call_count", 0.0) + 1.0
                    )
                    self.frame_profile["ubr_submit_count"] = (
                        self.frame_profile.get("ubr_submit_count", 0.0) + 1.0
                    )
                k = j
            else:
                self._draw_item(records[k][5])
                if self.profile_enabled:
                    self.frame_profile["draw_call_count"] = (
                        self.frame_profile.get("draw_call_count", 0.0) + 1.0
                    )
                k += 1
        self._last_active_state = active_state

    @staticmethod
    def _pass_accepts(render_pass: RenderPass, item: RenderItem) -> bool:
        """Returns whether an item's layer falls within a pass's bounds."""
        return (
            render_pass.min_layer is None or item.layer >= render_pass.min_layer
        ) and (render_pass.max_layer is None or item.layer <= render_pass.max_layer)

    def _apply_state(
        self,
        active_state_id: int,
        next_state_id: int,
        viewport: RectType | None,
        viewport_active: bool,
        target: RenderTexture | None = None,
    ) -> int:
        """Transitions GPU state, returning the new active state id.

        Resets the previous state, then enables the next state's
        scissor (clipped to the viewport), blend mode, and shader.

        Args:
            active_state_id: Currently active state id.
            next_state_id: State id to transition to.
            viewport: Active viewport scissor rect, if any.
            viewport_active: Whether a viewport scissor is currently set.
            target: Active render target texture, if any.

        Returns:
            The new active state id.
        """
        if active_state_id == next_state_id:
            return active_state_id
        self._reset_state(active_state_id, viewport_active)
        state = self.state_cache.get(next_state_id)
        if state.scissor is not None:
            sx, sy, sw, sh = (
                aabb_intersection(viewport, state.scissor)
                if viewport is not None
                else state.scissor
            )
            self.canvas.begin_scissor_mode(
                *(
                    int(v)
                    for v in self._map_scissor_to_physical((sx, sy, sw, sh), target)
                )
            )
        elif viewport_active and viewport is not None:
            vx, vy, vw, vh = self._map_scissor_to_physical(viewport, target)
            self.canvas.begin_scissor_mode(int(vx), int(vy), int(vw), int(vh))
        if state.blend_mode != BlendMode.ALPHA:
            self.canvas.begin_blend_mode(int(state.blend_mode))
        if state.shader is not None:
            self.canvas.begin_shader_mode(state.shader)
        return next_state_id

    def _map_scissor_to_physical(
        self, rect: RectType, target: RenderTexture | None
    ) -> RectType:
        """Convert virtual scissor rect to physical pixels in CANVAS_ITEMS mode."""
        if target is not None:
            return rect
        window = self.one_or_none("@Window", scope="global")
        if (
            window is not None
            and getattr(window, "is_virtual_active", False)
            and getattr(window, "stretch_mode", None) == "canvas_items"
        ):
            vp = window.viewport
            x, y, w, h = rect
            return (
                vp.x + x * vp.scale_x,
                vp.y + y * vp.scale_y,
                w * vp.scale_x,
                h * vp.scale_y,
            )
        return rect

    def _reset_state(self, state_id: int, viewport_active: bool) -> None:
        """Ends the GPU modes enabled by a state (shader/blend/scissor).

        Args:
            state_id: State id whose modes should be ended.
            viewport_active: Whether a viewport scissor must also be ended.
        """
        state = (
            self.state_cache.get(state_id) if state_id != 0 else DEFAULT_RENDER_STATE
        )
        if state.shader is not None:
            self.canvas.end_shader_mode()
        if state.blend_mode != BlendMode.ALPHA:
            self.canvas.end_blend_mode()
        if state.scissor is not None or viewport_active:
            window = self.one_or_none("@Window", scope="global")
            if (
                window is not None
                and getattr(window, "is_virtual_active", False)
                and getattr(window, "stretch_mode", None) == "canvas_items"
            ):
                vp = window.viewport
                self.canvas.begin_scissor_mode(
                    int(vp.x), int(vp.y), int(vp.width), int(vp.height)
                )
            else:
                self.canvas.end_scissor_mode()

    def _draw_item(self, item: RenderItem) -> None:
        """Draws one queued non-sprite item (text/mesh/custom)."""
        payload = item.payload
        if isinstance(payload, TextItem):
            self.canvas.draw_text(**payload.payload)
        elif isinstance(payload, MeshItem):
            if self._mesh_backend is None:
                from .mesh_backend import MeshBackend

                self._mesh_backend = MeshBackend()
            state = (
                self.state_cache.get(item.state_id)
                if item.state_id != 0
                else DEFAULT_RENDER_STATE
            )
            self._mesh_backend.submit(
                payload.geometry,
                pos=payload.pos,
                origin=payload.origin,
                scale=payload.scale,
                rotation=payload.rotation,
                tint=payload.tint,
                texture=payload.texture,
                active_shader=state.shader,
            )
        elif isinstance(payload, CustomItem):
            payload.draw_func(self.canvas)
