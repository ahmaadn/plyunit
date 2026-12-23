"""Shared pytest configuration and fixtures for ply-editor tests."""

from __future__ import annotations

import sys
from collections.abc import Generator
from pathlib import Path
from typing import Any

import pytest
from imgui_bundle import imgui

EDITOR_ROOT = Path(__file__).resolve().parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.services.project_service import ProjectService  # noqa: E402


class FakeRawTexture:
    """Minimal texture handle compatible with ``imgui.ImTextureRef``."""

    def __init__(self, tex_id: int = 1, width: int = 32, height: int = 32) -> None:
        self.id = tex_id
        self.width = width
        self.height = height


class FakeTexture:
    """Minimal ``Texture2D`` test double."""

    def __init__(
        self,
        tex_id: int = 1,
        width: int = 32,
        height: int = 32,
        source_rect: tuple[float, float, float, float] | None = None,
    ) -> None:
        self.raw_texture = FakeRawTexture(tex_id=tex_id, width=width, height=height)
        self.source_rect = source_rect or (0.0, 0.0, float(width), float(height))


@pytest.fixture
def imgui_ctx() -> Generator[None]:
    """Create and tear down an isolated Dear ImGui context."""
    ctx = imgui.create_context()
    try:
        io = imgui.get_io()
        io.display_size = imgui.ImVec2(1280.0, 720.0)
        yield
    finally:
        imgui.destroy_context(ctx)


@pytest.fixture
def project_service(tmp_path: Path) -> ProjectService:
    """Construct a ``ProjectService`` isolated from ``data/settings.json``."""
    return ProjectService(global_config_path=tmp_path / "settings.json")


def make_project_service(tmp_path: Path) -> ProjectService:
    """Helper to create an isolated ``ProjectService`` in tests with custom paths."""
    return ProjectService(global_config_path=tmp_path / "settings.json")


__all__ = (
    "EDITOR_ROOT",
    "FakeRawTexture",
    "FakeTexture",
    "imgui_ctx",
    "make_project_service",
    "project_service",
)
