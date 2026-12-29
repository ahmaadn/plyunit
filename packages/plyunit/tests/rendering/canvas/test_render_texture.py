"""Render-target and sampling operations using concrete raylib handles."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from raylib.enums import TextureFilter

from plyunit.handler import RenderTexture, Texture2D
from plyunit.rendering import canvas


@pytest.fixture
def backend(monkeypatch):
    raw_texture = SimpleNamespace(id=12, width=10, height=20, format=7)
    raw_target = SimpleNamespace(id=4, texture=raw_texture)
    fake = SimpleNamespace(
        ffi=SimpleNamespace(addressof=lambda x: x),
        LoadRenderTexture=Mock(return_value=raw_target),
        UnloadRenderTexture=Mock(),
        BeginTextureMode=Mock(),
        EndTextureMode=Mock(),
        DrawTexturePro=Mock(),
        GenTextureMipmaps=Mock(),
        SetTextureFilter=Mock(),
        TEXTURE_FILTER_POINT=0,
        TEXTURE_FILTER_BILINEAR=1,
        TEXTURE_FILTER_TRILINEAR=2,
        TEXTURE_FILTER_ANISOTROPIC_4X=3,
        TEXTURE_FILTER_ANISOTROPIC_8X=4,
        TEXTURE_FILTER_ANISOTROPIC_16X=5,
        WHITE=(255, 255, 255, 255),
    )
    monkeypatch.setattr(canvas, "rl", fake)
    return fake, raw_target


def test_render_target_operations_unwrap_only_inside_adapter(backend):
    fake, raw_target = backend
    target = canvas.load_render_texture(10, 20)
    assert isinstance(target, RenderTexture)
    assert target.raw_render_texture is raw_target
    assert target.texture is target.texture
    assert isinstance(target.texture, Texture2D)
    canvas.begin_texture_mode(target)
    canvas.draw_texture(
        texture=target.texture, source=(0, 0, 8, 8), dest=(1, 2, 8, 8)
    )
    canvas.end_texture_mode()
    canvas.gen_mipmaps(target)
    canvas.unload_render_texture(target)
    fake.BeginTextureMode.assert_called_once_with(raw_target)
    fake.DrawTexturePro.assert_called_once_with(
        raw_target.texture, (0.0, 0.0, 8.0, 8.0), (1.0, 2.0, 8.0, 8.0), (0.0, 0.0), 0.0, fake.WHITE
    )
    fake.GenTextureMipmaps.assert_called_once_with(raw_target.texture)
    fake.UnloadRenderTexture.assert_called_once_with(raw_target)


@pytest.mark.parametrize(
    ("filter_mode", "expected"),
    [
        (TextureFilter.TEXTURE_FILTER_POINT, 0),
        (TextureFilter.TEXTURE_FILTER_BILINEAR, 1),
        (TextureFilter.TEXTURE_FILTER_TRILINEAR, 2),
        (TextureFilter.TEXTURE_FILTER_ANISOTROPIC_4X, 3),
        (TextureFilter.TEXTURE_FILTER_ANISOTROPIC_8X, 4),
        (TextureFilter.TEXTURE_FILTER_ANISOTROPIC_16X, 5),
        (0, 0),
        (1, 1),
        (2, 2),
    ],
)
@pytest.mark.parametrize("use_target", [True, False])
def test_sampling_modes_use_raylib_enum_or_int(
    backend, filter_mode, expected, use_target
):
    fake, raw = backend
    target = RenderTexture(raw)
    canvas.set_texture_filter(target if use_target else target.texture, filter_mode)
    fake.SetTextureFilter.assert_called_once_with(raw.texture, expected)


@pytest.mark.parametrize("bad_mode", ["point", True, False, 99, -1])
def test_sampling_rejects_invalid_filter_modes(backend, bad_mode):
    fake, raw = backend
    with pytest.raises(ValueError):
        canvas.set_texture_filter(RenderTexture(raw), bad_mode)
    fake.SetTextureFilter.assert_not_called()


@pytest.fixture
def character_canvas(monkeypatch):
    from examples import example_ysort as example

    target = SimpleNamespace(texture=object())
    drawing = SimpleNamespace(
        load_render_texture=Mock(return_value=target),
        unload_render_texture=Mock(),
        begin_texture_mode=Mock(),
        end_texture_mode=Mock(),
        begin_blend_mode=Mock(),
        end_blend_mode=Mock(),
        clear_background=Mock(),
        set_texture_filter=Mock(),
        draw_ellipse=Mock(),
        draw_rectangle=Mock(),
        draw_circle=Mock(),
        draw_text=Mock(),
        draw_texture=Mock(),
    )
    native = SimpleNamespace(
        rlSetBlendFactorsSeparate=Mock(),
        RL_SRC_ALPHA=770,
        RL_ONE_MINUS_SRC_ALPHA=771,
        RL_ONE=1,
        RL_FUNC_ADD=32774,
        TEXTURE_FILTER_BILINEAR=1,
    )
    monkeypatch.setattr(example, "rl", native)
    monkeypatch.setattr(example, "rl_defs", native)
    monkeypatch.setattr(
        example.Character,
        "one",
        lambda self, *args, **kwargs: SimpleNamespace(canvas=drawing),
    )
    return example, drawing, target, native


@pytest.mark.parametrize("is_player", [False, True])
def test_ysort_character_bakes_once_and_draws_one_filtered_image(
    character_canvas, monkeypatch, is_player
):
    example, drawing, target, native = character_canvas
    character = example.Character("Player", (80, 120, 220, 255), is_player=is_player)
    character.on_enter_tree()
    character.on_enter_tree()
    drawing.load_render_texture.assert_called_once_with(40, 68)
    drawing.begin_texture_mode.assert_called_once_with(target)
    drawing.clear_background.assert_called_once_with((0, 0, 0, 0))
    drawing.begin_blend_mode.assert_called_once_with(
        example.pu.BlendMode.CUSTOM_SEPARATE
    )
    drawing.end_blend_mode.assert_called_once_with()
    drawing.end_texture_mode.assert_called_once_with()
    drawing.set_texture_filter.assert_called_once_with(target, 1)
    native.rlSetBlendFactorsSeparate.assert_called_once_with(
        770, 771, 1, 771, 32774, 32774
    )
    assert character.blend_mode == example.pu.BlendMode.ALPHA_PREMULTIPLY
    assert drawing.draw_text.call_count == int(is_player)
    primitive_counts = [
        method.call_count
        for method in (
            drawing.draw_ellipse,
            drawing.draw_rectangle,
            drawing.draw_circle,
            drawing.draw_text,
        )
    ]
    for position in [(300.25, 250.75), (-30.25, -20.75), (300.5, 249.5)]:
        monkeypatch.setattr(
            character,
            "world_transform_lerp",
            lambda pos=position: SimpleNamespace(position=pos),
        )
        character.draw(drawing)
        drawing.draw_texture.assert_called_with(
            texture=target.texture,
            source=(0, 0, 40, -68),
            dest=(position[0] - 20, position[1] - 58, 40, 68),
        )
    assert primitive_counts == [
        method.call_count
        for method in (
            drawing.draw_ellipse,
            drawing.draw_rectangle,
            drawing.draw_circle,
            drawing.draw_text,
        )
    ]
    assert drawing.draw_texture.call_count == 3
    character.on_exit_tree()
    character.on_exit_tree()
    drawing.unload_render_texture.assert_called_once_with(target)
    assert character._sprite is None
    character.draw(drawing)
    assert drawing.draw_texture.call_count == 3
    character.on_enter_tree()
    assert drawing.load_render_texture.call_count == 2
    character.on_exit_tree()
    assert drawing.unload_render_texture.call_count == 2


@pytest.mark.parametrize("stage", ["draw", "filter"])
def test_ysort_character_frees_texture_if_baking_fails(character_canvas, stage):
    example, drawing, target, native = character_canvas
    character = example.Character("Player", (80, 120, 220, 255), is_player=True)
    failing_call = (
        drawing.draw_rectangle if stage == "draw" else drawing.set_texture_filter
    )
    failing_call.side_effect = RuntimeError("bake failed")
    with pytest.raises(RuntimeError, match="bake failed"):
        character.on_enter_tree()
    drawing.end_blend_mode.assert_called_once_with()
    drawing.end_texture_mode.assert_called_once_with()
    drawing.unload_render_texture.assert_called_once_with(target)
    assert character._sprite is None
    assert character._canvas is None


@pytest.mark.parametrize("module_name", ["example_ysort", "example_render_target"])
def test_moving_examples_enable_antialiasing_and_display_synced_pacing(
    monkeypatch, module_name
):
    from importlib import import_module

    example = import_module(f"examples.{module_name}")
    events = []
    native = SimpleNamespace(
        FLAG_VSYNC_HINT=64,
        FLAG_MSAA_4X_HINT=32,
        SetConfigFlags=lambda flags: events.append(("flags", flags)),
    )
    application = SimpleNamespace(run=Mock())

    def initialize(app, config):
        assert events == [("flags", 96)]
        assert config.target_fps == 0
        assert config.fixed_update_hz == 60
        events.append(("init", config.target_fps))
        for svc in list(app.global_units._service_order.values()):
            detach = getattr(svc, "_detach_from_app", None)
            if detach is not None:
                detach(app)
        app.destroy()
        return application

    monkeypatch.setattr(example, "rl", native)
    monkeypatch.setattr(example.pu, "init", initialize)
    example.main()
    application.run.assert_called_once_with()
