"""Tests for SpriteRenderer component."""

from __future__ import annotations

import math
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from plyunit.components.sprite import SpriteRenderer
from plyunit.components.transform import Transform2D
from plyunit.core.units.node_unit import NodeUnit
from plyunit.rendering.render_context import RenderContext


def _make_texture(
    width: int = 32,
    height: int = 16,
    source_rect: tuple[float, float, float, float] | None = None,
) -> SimpleNamespace:
    return SimpleNamespace(
        width=width,
        height=height,
        source_rect=source_rect
        if source_rect is not None
        else (0.0, 0.0, float(width), float(height)),
    )


def _make_node(
    *,
    pos: tuple[float, float] = (10.0, 20.0),
    rotation: float = 0.0,
    layer: int = 2,
    z_index: int = 5,
    pass_name: str = "world",
    screen_space: bool = False,
    assets: dict[str, SimpleNamespace] | None = None,
    alpha: float = 1.0,
) -> NodeUnit:
    node = NodeUnit(name="sprite_node")
    node.layer = layer
    node.z_index = z_index
    node.pass_name = pass_name
    node.screen_space = screen_space
    node.transform.set_position(*pos)
    node.transform.set_rotation(rotation)
    node.transform.recalc_world(None)
    node.transform.reset_interpolation()

    asset_map = assets or {}
    window = SimpleNamespace(alpha=alpha)
    asset_mgr = SimpleNamespace(get_asset=lambda key: asset_map[key])

    def fake_one(ref: str, scope: str = "mixed"):
        _ = scope
        if ref == "@Window":
            return window
        if ref == "@Assets":
            return asset_mgr
        raise KeyError(ref)

    node.one = fake_one  # type: ignore[method-assign]
    return node


def test_on_start_requires_asset_key_or_texture() -> None:
    comp = SpriteRenderer()
    with pytest.raises(ValueError, match="Either asset_id or texture must be provided"):
        comp.on_start()

    with pytest.raises(RuntimeError, match="requires an asset_id or texture handle"):
        comp.texture()


def test_texture_resolution_and_setters() -> None:
    tex_a = _make_texture(16, 16)
    tex_b = _make_texture(64, 32)
    node = _make_node(assets={"hero": tex_a})

    comp = SpriteRenderer(asset_id="hero")
    node.add_component(comp)
    assert comp.texture() is tex_a

    comp.set_texture(texture=tex_b)
    assert comp.texture() is tex_b
    assert comp._asset_id is None

    comp.set_texture(asset_id="hero")
    assert comp.texture() is tex_a
    assert comp._texture is None

    with pytest.raises(ValueError, match="Either asset_id or texture must be provided"):
        comp.set_texture()

    with pytest.raises(ValueError, match="not both"):
        SpriteRenderer(asset_id="hero", texture=tex_a)
    with pytest.raises(ValueError, match="non-empty"):
        SpriteRenderer(asset_id="")

    comp.set_source_rect((4.0, 8.0, 12.0, 10.0))
    assert comp.source_rect == (4.0, 8.0, 12.0, 10.0)
    comp.set_source_rect(None)
    assert comp.source_rect is None


def test_render_submit_hidden_is_noop() -> None:
    tex = _make_texture()
    node = _make_node()
    comp = SpriteRenderer(texture=tex, visible=False)
    node.add_component(comp)

    renderer = MagicMock()
    comp.render_submit(renderer)
    comp.render_submit_fast(
        renderer,
        Transform2D(),
        pass_name="world",
        state_id=0,
        y_sort=False,
        y_sort_origin=0.0,
        screen_space=False,
    )
    renderer.render_sprite.assert_not_called()


def test_render_submit_with_context_and_without_context() -> None:
    tex = _make_texture(32, 16)
    node = _make_node(pos=(10.0, 20.0), alpha=0.5)
    # Create movement so lerped != world
    node.transform.set_position(30.0, 60.0)
    node.transform.recalc_world(None)

    comp = SpriteRenderer(
        texture=tex,
        pivot=(4.0, 2.0),
        tint=(200, 150, 100, 255),
        scale=2.0,
        flip_x=True,
        flip_y=True,
    )
    node.add_component(comp)

    renderer = MagicMock()
    # With RenderContext
    ctx = RenderContext(
        pass_name="ui",
        state_id=9,
        y_sort=True,
        y_sort_origin=42.0,
        screen_space=True,
        render_transform=Transform2D(position=(5.0, 6.0), rotation=15.0),
    )
    comp.render_submit(renderer, ctx)
    kwargs = renderer.render_sprite.call_args.kwargs
    assert kwargs["z"] == 5
    assert kwargs["layer"] == 2
    assert kwargs["pos"] == (5.0, 6.0)
    assert kwargs["rotation"] == 15.0
    assert kwargs["pass_name"] == "ui"
    assert kwargs["state_id"] == 9
    assert kwargs["y_sort"] is True
    assert kwargs["y_sort_origin"] == 42.0
    assert kwargs["screen_space"] is True
    assert kwargs["source"] == (32.0, 16.0, -32.0, -16.0)

    # Without context, interpolation enabled
    renderer.reset_mock()
    comp.render_submit(renderer)
    kwargs = renderer.render_sprite.call_args.kwargs
    assert kwargs["pos"] == (20.0, 40.0)
    assert kwargs["pass_name"] == "world"
    assert kwargs["state_id"] is None

    # Without context, interpolation disabled
    renderer.reset_mock()
    comp.use_interpolation = False
    comp.render_submit(renderer)
    kwargs = renderer.render_sprite.call_args.kwargs
    assert kwargs["pos"] == (30.0, 60.0)


def test_render_submit_fast_overrides_layer_and_z_index() -> None:
    tex = _make_texture(20, 10)
    node = _make_node(layer=1, z_index=2)
    comp = SpriteRenderer(
        texture=tex,
        source_rect=(2.0, 3.0, 8.0, 6.0),
        layer=7,
        z_index=9,
        flip_x=True,
    )
    node.add_component(comp)

    renderer = MagicMock()
    tf = Transform2D(position=(100.0, 200.0), rotation=30.0)
    comp.render_submit_fast(
        renderer,
        tf,
        pass_name="fg",
        state_id=3,
        y_sort=True,
        y_sort_origin=200.0,
        screen_space=True,
    )
    kwargs = renderer.render_sprite.call_args.kwargs
    assert kwargs["layer"] == 7
    assert kwargs["z"] == 9
    assert kwargs["pos"] == (100.0, 200.0)
    assert kwargs["rotation"] == 30.0
    assert kwargs["source"] == (10.0, 3.0, -8.0, 6.0)
    assert kwargs["pass_name"] == "fg"
    assert kwargs["state_id"] == 3
    assert kwargs["screen_space"] is True


def test_get_render_bounds_cases() -> None:
    # Hidden returns None
    hidden = SpriteRenderer(texture=_make_texture(), visible=False)
    assert hidden.get_render_bounds() is None

    # Zero-size texture returns None
    node = _make_node(pos=(50.0, 60.0))
    zero_comp = SpriteRenderer(texture=_make_texture(0, 0))
    node.add_component(zero_comp)
    assert zero_comp.get_render_bounds() is None

    # Replace with real sized texture, axis-aligned
    node.destroy_component(zero_comp)
    comp = SpriteRenderer(
        texture=_make_texture(32, 16),
        pivot=(4.0, 2.0),
        scale=2.0,
        use_interpolation=False,
    )
    node.add_component(comp)
    assert comp.get_render_bounds() == (46.0, 58.0, 64.0, 32.0)

    # Rotated 90 degrees around pivot (4, 2) at pos (50, 60) with size (64, 32):
    # corners relative to pivot: (-4, -2), (60, -2), (60, 30), (-4, 30)
    # after +90 deg (x' = -y, y' = x) + (50, 60):
    # (52, 56), (52, 120), (20, 120), (20, 56) -> (20, 56, 32, 64)
    node.transform.set_rotation(90.0)
    node.transform.recalc_world(None)
    node.transform.reset_interpolation()
    comp.use_interpolation = True
    bounds = comp.get_render_bounds()
    assert bounds is not None
    assert math.isclose(bounds[0], 20.0, abs_tol=1e-6)
    assert math.isclose(bounds[1], 56.0, abs_tol=1e-6)
    assert math.isclose(bounds[2], 32.0, abs_tol=1e-6)
    assert math.isclose(bounds[3], 64.0, abs_tol=1e-6)
