"""Lazy facade for the ``RenderPipeline`` service."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from ._models import PingPongPool, PipelineStage
    from ._types import StageBindCallback, StageDrawCallback
    from .exceptions import RenderPipelineError
    from .service import RenderPipeline

__all__ = (
    "PingPongPool",
    "PipelineStage",
    "RenderPipeline",
    "RenderPipelineError",
    "StageBindCallback",
    "StageDrawCallback",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "PingPongPool": "plyunit.services.render_pipeline._models",
        "PipelineStage": "plyunit.services.render_pipeline._models",
        "RenderPipeline": "plyunit.services.render_pipeline.service",
        "RenderPipelineError": "plyunit.services.render_pipeline.exceptions",
        "StageBindCallback": "plyunit.services.render_pipeline._types",
        "StageDrawCallback": "plyunit.services.render_pipeline._types",
    },
    global_dict=globals(),
    all_exports=__all__,
)
