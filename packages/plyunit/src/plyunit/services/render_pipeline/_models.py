"""Models and lazy ping-pong render target pool for ``RenderPipeline``."""

from __future__ import annotations

from dataclasses import dataclass

from plyunit.handler import RenderTexture, Shader
from plyunit.rendering.canvas import load_render_texture, unload_render_texture
from plyunit.rendering.enum import BlendMode

from ._types import StageBindCallback, StageDrawCallback

__all__ = ("PingPongPool", "PipelineStage")


@dataclass(slots=True)
class PipelineStage:
    """Single post-processing stage (shader pass and/or custom draw callback)."""

    name: str
    shader: Shader | None = None
    custom_draw: StageDrawCallback | None = None
    enabled: bool = True
    on_bind: StageBindCallback | None = None
    resolution_scale: float = 1.0
    blend_mode: BlendMode = BlendMode.ALPHA


class PingPongPool:
    """Lazy allocator for pairs of ``RenderTexture`` targets keyed by ``(w, h)``."""

    def __init__(self) -> None:
        self._pairs: dict[tuple[int, int], list[RenderTexture]] = {}

    def acquire_pair(
        self, width: int, height: int
    ) -> tuple[RenderTexture, RenderTexture]:
        key = (width, height)
        pair = self._pairs.get(key)
        if pair is None:
            first = load_render_texture(width, height)
            try:
                second = load_render_texture(width, height)
            except BaseException:
                unload_render_texture(first)
                raise
            pair = [first, second]
            self._pairs[key] = pair
        return pair[0], pair[1]

    def release_all(self) -> None:
        for pair in self._pairs.values():
            for rt in pair:
                unload_render_texture(rt)
        self._pairs.clear()
