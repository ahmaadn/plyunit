"""Exceptions for :mod:`plyunit.services.render_pipeline`."""

from __future__ import annotations

__all__ = ("RenderPipelineError",)


class RenderPipelineError(Exception):
    """Raised on invalid or duplicate ``RenderPipeline`` configuration."""
