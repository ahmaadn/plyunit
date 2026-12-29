"""Regression tests for lazy root facades, optional features, and removed paths."""

from __future__ import annotations

import importlib
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import plyunit
import plyunit.services.imgui as imgui_facade


def test_physics_facade_exports_service() -> None:
    import plyunit.services.physics as physics_facade
    from plyunit.services.physics.service import Physics

    assert physics_facade.Physics is Physics
    assert plyunit.Physics is Physics
    for removed in ("ports", "IPhysics", "AreaStateView", "BodyStateView"):
        assert removed not in plyunit.__all__
        assert not hasattr(plyunit, removed)
    for removed in ("IPhysics", "AreaStateView", "BodyStateView"):
        assert removed not in physics_facade.__all__
        assert not hasattr(physics_facade, removed)


def test_services_and_handles_resolve_to_concrete_modules() -> None:
    from plyunit import handler
    from plyunit.rendering.canvas import Canvas2D
    from plyunit.rendering.ubr import UnifiedBufferBatch
    from plyunit.services import assets as assets_facade
    from plyunit.nodes.camera2d import Camera2D
    from plyunit.services.assets import Assets
    from plyunit.services.audio import Audio
    from plyunit.services.input import Gamepad, Input, Mouse, Touch
    from plyunit.services.shaders import Shaders
    from plyunit.services.text import ShapedText, TemplateText, Text
    from plyunit.services.window import Window

    assert plyunit.Assets is Assets
    assert not hasattr(assets_facade, "ImageProcessor")
    assert "ImageProcessor" not in assets_facade.__all__
    assert plyunit.Audio is Audio
    assert plyunit.Camera2D is Camera2D
    assert plyunit.Canvas2D is Canvas2D
    assert isinstance(Canvas2D(), Canvas2D)
    assert plyunit.UnifiedBufferBatch is UnifiedBufferBatch
    assert plyunit.Text is Text
    assert plyunit.ShapedText is ShapedText
    assert plyunit.TemplateText is TemplateText
    assert plyunit.Shaders is Shaders
    assert plyunit.Window is Window
    assert plyunit.Input is Input
    assert plyunit.Mouse is Mouse
    assert plyunit.Gamepad is Gamepad
    assert plyunit.Touch is Touch
    for name in (
        "Image",
        "Texture2D",
        "RenderTexture",
        "Shader",
        "Font",
        "StreamingTexture",
    ):
        assert getattr(plyunit, name) is getattr(handler, name)


def test_imgui_facade_resolves_and_caches_service(monkeypatch) -> None:
    selected = object()
    backend = SimpleNamespace(ImGui=selected)
    load = Mock(return_value=backend)
    monkeypatch.delitem(vars(imgui_facade), "ImGui", raising=False)
    monkeypatch.setattr("plyunit._lazy.importlib.import_module", load)
    try:
        assert "DrawCallback" in imgui_facade.__all__
        assert "ImGui" in imgui_facade.__all__
        assert "ImGui" in dir(imgui_facade)
        load.assert_not_called()
        assert imgui_facade.ImGui is selected
        assert vars(imgui_facade)["ImGui"] is selected
        backend.ImGui = object()
        assert imgui_facade.ImGui is selected
        load.assert_called_once_with("plyunit.services.imgui.service")
    finally:
        vars(imgui_facade).pop("ImGui", None)


def test_imgui_root_export_resolves_to_service() -> None:
    pytest.importorskip("imgui_bundle")
    pytest.importorskip("OpenGL")
    from plyunit.services.imgui.service import ImGui

    assert imgui_facade.ImGui is ImGui
    assert plyunit.ImGui is ImGui


@pytest.mark.parametrize("facade", [plyunit, imgui_facade])
@pytest.mark.parametrize(
    "name",
    ["ImGuiBackend", "build_imgui_service", "RemovedPlyunitApi", "__missing__"],
)
def test_unknown_imgui_exports_fail_without_loading(monkeypatch, facade, name) -> None:
    load = Mock(side_effect=AssertionError("unknown names must not import service"))
    monkeypatch.setattr("plyunit._lazy.importlib.import_module", load)
    assert name not in facade.__all__
    assert name not in dir(facade)
    with pytest.raises(AttributeError, match=name):
        getattr(facade, name)
    load.assert_not_called()


@pytest.mark.parametrize("dependency", ["imgui_bundle", "OpenGL.GL"])
def test_imgui_facade_preserves_dependency_import_error(
    monkeypatch, dependency
) -> None:
    error = ModuleNotFoundError(f"No module named {dependency!r}", name=dependency)
    monkeypatch.delitem(vars(imgui_facade), "ImGui", raising=False)
    monkeypatch.setattr(
        "plyunit._lazy.importlib.import_module", Mock(side_effect=error)
    )

    with pytest.raises(ModuleNotFoundError) as caught:
        _ = imgui_facade.ImGui

    assert caught.value is error
    assert "ImGui" not in vars(imgui_facade)


def test_shared_exports_resolve_cleanly() -> None:
    from plyunit.services.animations import Animations
    from plyunit.services.particles import (
        ParticlePool,
        ParticleView,
        TileMapCollider,
        particle_effect,
        register_particle,
    )
    from plyunit.services.particles._models import SpriteSheetAnimation
    from plyunit.services.spatial_index import SpatialIndex

    assert plyunit.Animations is Animations
    assert plyunit.ParticlePool is ParticlePool
    assert plyunit.ParticleView is ParticleView
    assert plyunit.SpriteSheetAnimation is SpriteSheetAnimation
    assert plyunit.TileMapCollider is TileMapCollider
    assert plyunit.particle_effect is particle_effect
    assert plyunit.register_particle is register_particle
    assert plyunit.SpatialIndex is SpatialIndex


@pytest.mark.parametrize(
    "name",
    [
        "AssetsLoader",
        "ShaderLoader",
        "AudioBackend",
        "Canvas",
        "get_assets_loader",
        "ImageProcessor",
        "ShaderUniform",
        "TextureFilter",
        "TextureWrap",
    ],
)
def test_removed_api_is_not_reintroduced(name: str) -> None:
    with pytest.raises(AttributeError):
        getattr(plyunit, name)


@pytest.mark.parametrize(
    "module_name",
    [
        "plyunit._enums",
        "plyunit.assets",
        "plyunit.audio",
        "plyunit.backends",
        "plyunit.backends.interfaces",
        "plyunit.backends.imgui",
        "plyunit.backends.imgui.raylib_integration",
        "plyunit.backends.integrations",
        "plyunit.backends.integrations.raylib",
        "plyunit.backends.ports",
        "plyunit.backends.ports._unit",
        "plyunit.backends.ports.physics",
        "plyunit.services.physics._protocols",
        "plyunit.backends.ports.assets",
        "plyunit.backends.ports.audio",
        "plyunit.backends.ports.camera2d",
        "plyunit.backends.ports.handler",
        "plyunit.backends.ports.imgui",
        "plyunit.backends.ports.input",
        "plyunit.backends.ports.renderer",
        "plyunit.backends.ports.shaders",
        "plyunit.backends.ports.text",
        "plyunit.core.components.builtin",
        "plyunit.core.components.mesh2d",
        "plyunit.core.components.nine_patch",
        "plyunit.core.components.physics",
        "plyunit.core.components.shape",
        "plyunit.core.components.sprite",
        "plyunit.core.components.transform",
        "plyunit.nodes.physics",
        "plyunit.services.tilemap",
        "plyunit.services.tilemap.nodes",
        "plyunit.services.tilemap.service",
        "plyunit.core.particles",
        "plyunit.core.particles.pool",
        "plyunit.backends.physics.pymunk.pymunk_adapter",
        "plyunit.backends.physics.pymunk.static_body",
        "plyunit.rendering.draw_primitive",
    ],
)
def test_removed_packages_have_no_compatibility_shims(module_name: str) -> None:
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module(module_name)


def test_removed_primitive_rendering_apis_stay_removed_while_canvas_keeps_draw() -> (
    None
):
    import plyunit.rendering as rendering
    from plyunit.rendering import Canvas2D, RenderKind, Renderer

    assert not hasattr(rendering, "PrimitiveKind")
    assert "PrimitiveKind" not in rendering.__all__
    assert not hasattr(RenderKind, "PRIMITIVE")
    for method_name in (
        "render_rect",
        "render_circle",
        "render_line",
        "render_triangle",
        "render_rects",
        "render_circles",
        "render_lines",
        "render_triangles",
    ):
        assert not hasattr(Renderer, method_name)

    for canvas_method in (
        "draw_pixel",
        "draw_line",
        "draw_circle",
        "draw_ellipse",
        "draw_ring",
        "draw_rectangle",
        "draw_triangle",
        "draw_poly",
        "draw_rectangle_batch",
        "draw_circle_batch",
        "draw_line_batch",
        "draw_triangle_batch",
    ):
        assert hasattr(Canvas2D, canvas_method)


@pytest.mark.parametrize("name", ["PhysicsBackend", "build_physics_service"])
def test_removed_physics_exports_do_not_load_backend(name: str) -> None:
    import plyunit.services.physics as service

    for facade in (plyunit, service):
        assert name not in facade.__all__
        assert name not in dir(facade)
        with pytest.raises(AttributeError, match=name):
            getattr(facade, name)


def test_physics_exports_resolve_current_types_and_components() -> None:
    import plyunit.services.physics as service

    for name in ("Physics", "PhysicsBody", "PhysicsArea", "PhysicsDebugDraw"):
        assert getattr(plyunit, name) is getattr(service, name)
    for name in ("AABB", "BoxShape", "CircleShape", "CollisionFilter", "StaticBody"):
        assert getattr(plyunit, name) is getattr(service, name)


def test_core_services_and_ports_import_without_optional_backends() -> None:
    code = """
import importlib.abc
import sys

class BlockOptional(importlib.abc.MetaPathFinder):
    def find_spec(self, fullname, path=None, target=None):
        if fullname.split('.')[0] in {'pymunk', 'imgui_bundle', 'OpenGL'}:
            raise AssertionError(f'optional dependency imported: {fullname}')
        return None

sys.meta_path.insert(0, BlockOptional())
import plyunit
from plyunit import App, Animations, Shader, SpatialIndex, TemplateText
from plyunit import AABB, BoxShape, CollisionFilter, PhysicsHandle, StaticBody
from plyunit.services.physics.service import Physics
import plyunit.services.physics
import plyunit.services.imgui as imgui_facade
assert plyunit.Physics is Physics
assert plyunit.services.physics.Physics is Physics
assert imgui_facade.__all__ == ('DrawCallback', 'ImGui')
assert 'ImGui' in dir(imgui_facade)
assert 'plyunit.services.imgui.service' not in sys.modules
import plyunit.components
import plyunit.services.physics.nodes
import plyunit.nodes.tilemap
import plyunit.rendering
import plyunit.services.input
import plyunit.services.assets.schemas
import plyunit.services.audio._spatial
import plyunit.services.text
import plyunit.services.shaders
import plyunit.nodes.tilemap
assert not any(name.startswith('plyunit.backends.physics.pymunk') for name in sys.modules)
"""
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, timeout=20
    )
    assert result.returncode == 0, result.stdout + result.stderr
