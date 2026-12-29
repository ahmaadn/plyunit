"""``RenderPipeline``: multi-pass post-processing orchestrator with ping-pong RTs."""

from __future__ import annotations

from typing import TYPE_CHECKING

import raylib as rl

from plyunit.core.types import SizeType
from plyunit.core.units.service_unit import ServiceUnit
from plyunit.handler import RenderTexture
from plyunit.rendering.canvas import (
    begin_blend_mode,
    begin_shader_mode,
    begin_texture_mode,
    clear_background,
    end_blend_mode,
    end_shader_mode,
    end_texture_mode,
)
from plyunit.rendering.enum import BlendMode
from plyunit.utils.math import finite_float

from ._models import PingPongPool, PipelineStage
from .exceptions import RenderPipelineError

if TYPE_CHECKING:
    from plyunit.core.app import App

__all__ = ("RenderPipeline",)

_TRANSPARENT = (0, 0, 0, 0)
_WHITE = (255, 255, 255, 255)


def _validate_size(width: float, height: float) -> tuple[int, int]:
    w = int(finite_float(width, "width"))
    h = int(finite_float(height, "height"))
    if w <= 0 or h <= 0:
        raise ValueError("RenderPipeline size must have positive width and height")
    return (w, h)


def _blit_texture(
    src: RenderTexture,
    dst_w: float,
    dst_h: float,
) -> None:
    """Draw ``src`` flipped vertically (OpenGL FBO convention) into current target."""
    sw = float(src.width)
    sh = float(src.height)
    rl.DrawTexturePro(
        src.raw_texture,
        (0.0, 0.0, sw, -sh),
        (0.0, 0.0, float(dst_w), float(dst_h)),
        (0.0, 0.0),
        0.0,
        _WHITE,
    )


class RenderPipeline(ServiceUnit):
    """Runs an ordered chain of shader/custom stages with ping-pong targets."""

    def __init__(
        self,
        *,
        size: SizeType,
        tags: set[str] | None = None,
    ) -> None:
        w, h = _validate_size(size[0], size[1])
        super().__init__(
            name="RenderPipeline",
            tags={"service", "render_pipeline"} | (tags or set()),
        )
        self._size: tuple[int, int] = (w, h)
        self._stages: list[PipelineStage] = []
        self._pool = PingPongPool()
        self._shutdown_done = False

    @property
    def size(self) -> tuple[int, int]:
        return self._size

    @property
    def stages(self) -> tuple[PipelineStage, ...]:
        return tuple(self._stages)

    def resize(self, width: int, height: int) -> None:
        w, h = _validate_size(width, height)
        if (w, h) == self._size:
            return
        self._size = (w, h)
        self._pool.release_all()

    def add_stage(self, stage: PipelineStage, *, index: int = -1) -> None:
        if not stage.name:
            raise RenderPipelineError("PipelineStage name must be non-empty")
        if any(existing.name == stage.name for existing in self._stages):
            raise RenderPipelineError(f"Duplicate pipeline stage name: {stage.name!r}")
        scale = finite_float(stage.resolution_scale, "resolution_scale")
        if scale <= 0.0:
            raise ValueError("PipelineStage resolution_scale must be > 0")
        if stage.shader is None and stage.custom_draw is None:
            raise RenderPipelineError(
                f"PipelineStage {stage.name!r} requires shader or custom_draw"
            )
        if index < 0 or index >= len(self._stages):
            self._stages.append(stage)
        else:
            self._stages.insert(index, stage)

    def remove_stage(self, name: str) -> bool:
        for i, stage in enumerate(self._stages):
            if stage.name == name:
                del self._stages[i]
                return True
        return False

    def get_stage(self, name: str) -> PipelineStage | None:
        for stage in self._stages:
            if stage.name == name:
                return stage
        return None

    def set_stage_enabled(self, name: str, enabled: bool) -> None:
        stage = self.get_stage(name)
        if stage is None:
            raise RenderPipelineError(f"Unknown pipeline stage: {name!r}")
        stage.enabled = bool(enabled)

    def clear_stages(self) -> None:
        self._stages.clear()

    def _run_stage(
        self,
        stage: PipelineStage,
        src: RenderTexture,
        dst_size: tuple[int, int],
    ) -> None:
        dw, dh = dst_size
        clear_background(_TRANSPARENT)
        blend_active = stage.blend_mode != BlendMode.ALPHA
        shader_active = stage.shader is not None
        if blend_active:
            begin_blend_mode(int(stage.blend_mode))
        try:
            if shader_active and stage.shader is not None:
                if stage.on_bind is not None:
                    stage.on_bind(stage.shader, src, (float(dw), float(dh)))
                begin_shader_mode(stage.shader)
            try:
                if stage.custom_draw is not None:
                    stage.custom_draw(src, (float(dw), float(dh)))
                else:
                    _blit_texture(src, float(dw), float(dh))
            finally:
                if shader_active:
                    end_shader_mode()
        finally:
            if blend_active:
                end_blend_mode()

    def _restore_virtual_if_active(self) -> None:
        window = self.one_or_none("@Window", scope="global")
        if window is not None and getattr(window, "is_virtual_active", False):
            window.rebind_virtual_target()

    def execute(
        self,
        source: RenderTexture,
        *,
        target: RenderTexture | None = None,
    ) -> None:
        if self._shutdown_done:
            raise RuntimeError("Cannot execute RenderPipeline after shutdown()")

        active = [stage for stage in self._stages if stage.enabled]
        if not active:
            if target is source:
                return
            if target is not None:
                begin_texture_mode(target)
                try:
                    clear_background(_TRANSPARENT)
                    _blit_texture(source, float(target.width), float(target.height))
                finally:
                    end_texture_mode()
                    self._restore_virtual_if_active()
            else:
                _blit_texture(source, float(self._size[0]), float(self._size[1]))
            return

        current_src = source
        last_idx = len(active) - 1

        for idx, stage in enumerate(active):
            is_last = idx == last_idx
            scale = stage.resolution_scale
            stage_w = max(1, round(self._size[0] * scale))
            stage_h = max(1, round(self._size[1] * scale))

            if is_last and target is None:
                self._run_stage(stage, current_src, self._size)
                return

            if is_last and target is not None and target is not current_src:
                begin_texture_mode(target)
                try:
                    self._run_stage(stage, current_src, (target.width, target.height))
                finally:
                    end_texture_mode()
                    self._restore_virtual_if_active()
                return

            rt_a, rt_b = self._pool.acquire_pair(stage_w, stage_h)
            dst_rt = rt_b if current_src is rt_a else rt_a
            begin_texture_mode(dst_rt)
            try:
                self._run_stage(stage, current_src, (stage_w, stage_h))
            finally:
                end_texture_mode()
                self._restore_virtual_if_active()
            current_src = dst_rt

        if target is not None and target is not current_src:
            begin_texture_mode(target)
            try:
                clear_background(_TRANSPARENT)
                _blit_texture(current_src, float(target.width), float(target.height))
            finally:
                end_texture_mode()
                self._restore_virtual_if_active()

    def shutdown(self) -> None:
        if self._shutdown_done:
            return
        self._shutdown_done = True
        self._pool.release_all()

    def on_detach(self, app: App) -> None:
        _ = app
        self.shutdown()

    def destroy(self) -> None:
        self.shutdown()
        super().destroy()
