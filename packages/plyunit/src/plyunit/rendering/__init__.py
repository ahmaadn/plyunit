"""Raylib rendering pipeline, 2D canvas, UBR, frame buffers, and render state."""

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from .canvas import Canvas2D as Canvas2D
    from .enum import BlendMode, Layer, RenderKind
    from .frame_buffer import FrameBuffer
    from .render_context import RenderContext
    from .render_state import RenderPass, RenderState, RenderStateCache
    from .renderer import Renderer
    from .ubr import UnifiedBufferBatch as UnifiedBufferBatch

__all__ = (
    "BlendMode",
    "Canvas2D",
    "FrameBuffer",
    "Layer",
    "RenderContext",
    "RenderKind",
    "RenderPass",
    "RenderState",
    "RenderStateCache",
    "Renderer",
    "UnifiedBufferBatch",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "BlendMode": "plyunit.rendering.enum",
        "Layer": "plyunit.rendering.enum",
        "RenderKind": "plyunit.rendering.enum",
        "FrameBuffer": "plyunit.rendering.frame_buffer",
        "RenderContext": "plyunit.rendering.render_context",
        "RenderPass": "plyunit.rendering.render_state",
        "RenderState": "plyunit.rendering.render_state",
        "RenderStateCache": "plyunit.rendering.render_state",
        "Renderer": "plyunit.rendering.renderer",
        "Canvas2D": "plyunit.rendering.canvas",
        "UnifiedBufferBatch": "plyunit.rendering.ubr",
    },
    global_dict=globals(),
    all_exports=__all__,
)
