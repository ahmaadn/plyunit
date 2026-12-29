"""Raylib rendering pipeline, 2D canvas, UBR, frame buffers, and render state."""

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from .canvas import Canvas2D as Canvas2D
    from .enum import BlendMode, RenderKind
    from .frame_buffer import FrameBuffer
    from .mesh_backend import MeshBackend as MeshBackend
    from .render_context import RenderContext
    from .render_state import RenderPass, RenderState, RenderStateCache
    from .renderer import MeshItem, Renderer
    from .scopes import (
        blend_mode as blend_mode,
        scissor_mode as scissor_mode,
        shader_mode as shader_mode,
        stencil_mode as stencil_mode,
        texture_mode as texture_mode,
    )
    from .ubr import UnifiedBufferBatch as UnifiedBufferBatch

__all__ = (
    "BlendMode",
    "Canvas2D",
    "FrameBuffer",
    "MeshBackend",
    "MeshItem",
    "RenderContext",
    "RenderKind",
    "RenderPass",
    "RenderState",
    "RenderStateCache",
    "Renderer",
    "UnifiedBufferBatch",
    "blend_mode",
    "scissor_mode",
    "shader_mode",
    "stencil_mode",
    "texture_mode",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "BlendMode": "plyunit.rendering.enum",
        "RenderKind": "plyunit.rendering.enum",
        "FrameBuffer": "plyunit.rendering.frame_buffer",
        "MeshBackend": "plyunit.rendering.mesh_backend",
        "RenderContext": "plyunit.rendering.render_context",
        "RenderPass": "plyunit.rendering.render_state",
        "RenderState": "plyunit.rendering.render_state",
        "RenderStateCache": "plyunit.rendering.render_state",
        "MeshItem": "plyunit.rendering.renderer",
        "Renderer": "plyunit.rendering.renderer",
        "Canvas2D": "plyunit.rendering.canvas",
        "UnifiedBufferBatch": "plyunit.rendering.ubr",
        "blend_mode": "plyunit.rendering.scopes",
        "scissor_mode": "plyunit.rendering.scopes",
        "shader_mode": "plyunit.rendering.scopes",
        "stencil_mode": "plyunit.rendering.scopes",
        "texture_mode": "plyunit.rendering.scopes",
    },
    global_dict=globals(),
    all_exports=__all__,
)
