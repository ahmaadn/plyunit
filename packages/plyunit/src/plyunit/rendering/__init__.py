"""Raylib rendering pipeline, 2D canvas, UBR, frame buffers, and render state."""

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

from .enum import BlendMode, Layer, PrimitiveKind, RenderKind
from .frame_buffer import FrameBuffer
from .render_context import RenderContext
from .render_state import RenderPass, RenderState, RenderStateCache
from .renderer import Renderer

if TYPE_CHECKING:
    from .canvas import Canvas2D as Canvas2D
    from .ubr import UnifiedBufferBatch as UnifiedBufferBatch

__all__ = (
    "BlendMode",
    "Canvas2D",
    "FrameBuffer",
    "Layer",
    "PrimitiveKind",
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
        "Canvas2D": "plyunit.rendering.canvas",
        "UnifiedBufferBatch": "plyunit.rendering.ubr",
    },
    global_dict=globals(),
    all_exports=__all__,
)
