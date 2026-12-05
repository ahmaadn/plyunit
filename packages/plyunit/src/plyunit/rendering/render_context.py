"""Immutable render context carried through scene submission."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, cast

from plyunit.core.types import RectType

from .enum import BlendMode

if TYPE_CHECKING:
    from plyunit.core.components.transform import Transform2D
    from plyunit.handler import Shader


_UNSET = object()


@dataclass(frozen=True, slots=True)
class RenderContext:
    """Resolved render state carried along during scene submission.

    Attributes:
        pass_name: Target render pass name.
        layer: Render layer used for ordering.
        z: Additional z value within the layer.
        submit_index_base: Optional submit index base for batching.
        visible: Set to False to skip submission.
        screen_space: True when positioned in screen space.
        scissor: Optional scissor rect.
        blend_mode: Active blend mode.
        shader: Optional shader.
        state_id: Compact state id from ``RenderStateCache``.
        y_sort: Enables Y sorting for this layer.
        y_sort_origin: Y origin used for sorting.
        world_transform: Source entity's world transform.
        render_transform: Final transform used when drawing.
    """

    pass_name: str = "world"
    layer: int = 0
    z: float = 0.0
    submit_index_base: int | None = None
    visible: bool = True
    screen_space: bool = False
    scissor: RectType | None = None
    blend_mode: BlendMode = BlendMode.ALPHA
    shader: Shader | None = None
    state_id: int = 0
    y_sort: bool = False
    y_sort_origin: float = 0.0
    world_transform: Transform2D | None = None
    render_transform: Transform2D | None = None

    def derive(
        self,
        *,
        pass_name: str | object = _UNSET,
        layer: int | object = _UNSET,
        z: float | object = _UNSET,
        submit_index_base: int | object | None = _UNSET,
        visible: bool | object = _UNSET,
        screen_space: bool | object = _UNSET,
        scissor: RectType | object | None = _UNSET,
        blend_mode: BlendMode | object = _UNSET,
        shader: Shader | object | None = _UNSET,
        state_id: int | object = _UNSET,
        y_sort: bool | object = _UNSET,
        y_sort_origin: float | object = _UNSET,
        world_transform: Transform2D | object | None = _UNSET,
        render_transform: Transform2D | object | None = _UNSET,
    ) -> RenderContext:
        """Returns a derived ``RenderContext`` with certain fields replaced."""
        return RenderContext(
            pass_name=self.pass_name if pass_name is _UNSET else cast(str, pass_name),
            layer=self.layer if layer is _UNSET else cast(int, layer),
            z=self.z if z is _UNSET else cast(float, z),
            submit_index_base=self.submit_index_base
            if submit_index_base is _UNSET
            else cast("int | None", submit_index_base),
            visible=self.visible if visible is _UNSET else cast(bool, visible),
            screen_space=self.screen_space
            if screen_space is _UNSET
            else cast(bool, screen_space),
            scissor=self.scissor
            if scissor is _UNSET
            else cast("RectType | None", scissor),
            blend_mode=self.blend_mode
            if blend_mode is _UNSET
            else cast(BlendMode, blend_mode),
            shader=self.shader if shader is _UNSET else cast("Shader | None", shader),
            state_id=self.state_id if state_id is _UNSET else cast(int, state_id),
            y_sort=self.y_sort if y_sort is _UNSET else cast(bool, y_sort),
            y_sort_origin=self.y_sort_origin
            if y_sort_origin is _UNSET
            else cast(float, y_sort_origin),
            world_transform=self.world_transform
            if world_transform is _UNSET
            else cast("Transform2D | None", world_transform),
            render_transform=self.render_transform
            if render_transform is _UNSET
            else cast("Transform2D | None", render_transform),
        )
