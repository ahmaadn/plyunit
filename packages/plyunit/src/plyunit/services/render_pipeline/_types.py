"""Callback type aliases for :mod:`plyunit.services.render_pipeline`."""

from __future__ import annotations

from collections.abc import Callable

from plyunit.core.types import SizeType
from plyunit.handler import RenderTexture, Shader

__all__ = ("StageBindCallback", "StageDrawCallback")

type StageBindCallback = Callable[[Shader, RenderTexture, SizeType], None]
type StageDrawCallback = Callable[[RenderTexture, SizeType], None]
