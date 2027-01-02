from __future__ import annotations

import importlib
import json
from itertools import count
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

import plyunit.services.text.service as text_mod
from plyunit.core.units.service_unit import ServiceUnit
from plyunit.core.units.unit_registry import UnitRegistry
from plyunit.handler import Font
from plyunit.services.text.service import Text
from plyunit.services.text._cache import ShapeCache
from plyunit.services.text._models import TemplateText


def _fake_font(*, tex_id: int = 7, base_size: int = 16, advance: int = 8):
    return SimpleNamespace(
        baseSize=base_size,
        glyphCount=1,
        glyphPadding=0,
        texture=SimpleNamespace(id=tex_id, width=32, height=32, format=7, mipmaps=1),
        recs=[SimpleNamespace(x=0.0, y=0.0, width=8.0, height=12.0)],
        glyphs=[SimpleNamespace(offsetX=0, offsetY=0, advanceX=advance)],
    )


@pytest.fixture()
def env(monkeypatch: pytest.MonkeyPatch):
    registry = UnitRegistry()
    unit_mod = importlib.import_module("plyunit.core.units.unit")
    monkeypatch.setattr(unit_mod, "units", registry)
    default = _fake_font(tex_id=1)
    ids = count(2)
    image = SimpleNamespace(width=32, height=32)
    fake_rl = SimpleNamespace(
        GetFontDefault=Mock(return_value=default),
        LoadFont=Mock(side_effect=lambda path: _fake_font(tex_id=next(ids))),
        LoadFontFromMemory=Mock(side_effect=lambda *_: _fake_font(tex_id=next(ids))),
        LoadFontFromImage=Mock(side_effect=lambda *_: _fake_font(tex_id=next(ids))),
        LoadImage=Mock(return_value=image),
        LoadImageFromMemory=Mock(return_value=image),
        IsImageValid=Mock(return_value=True),
        IsFontValid=Mock(
            side_effect=lambda raw: raw.baseSize > 0 and raw.glyphCount > 0
        ),
        UnloadImage=Mock(),
        UnloadFont=Mock(),
        GetGlyphIndex=Mock(return_value=0),
        ffi=SimpleNamespace(NULL=None),
    )
    import plyunit.utils.io as io_mod
    from plyunit.handler import Image
    from plyunit.utils.vfs_uri import compute_content_hash

    orig_read_bytes = io_mod.read_bytes

    def _read_bytes_with_hash_stub(uri, **_):
        p = str(uri)
        if p.endswith(".json"):
            data = orig_read_bytes(p)
        else:
            data = f"FONTBYTES:{p}".encode("utf-8")
        return data, compute_content_hash(data)

    def _resolve_uri_stub(uri):
        if isinstance(uri, str) and uri.startswith(("vfs://", "uid://")):
            rel = uri.removeprefix("vfs://").removeprefix("uid://")
            return (rel, None, None)
        raise ValueError(f"Invalid asset URI: {uri!r}")

    monkeypatch.setattr(text_mod, "read_bytes_with_hash", _read_bytes_with_hash_stub)
    monkeypatch.setattr(text_mod, "resolve_asset_uri", _resolve_uri_stub)
    monkeypatch.setattr(
        io_mod, "read_bytes", lambda uri, **_: _read_bytes_with_hash_stub(uri)[0]
    )
    monkeypatch.setattr(
        text_mod.Image, "from_memory", classmethod(lambda cls, data, ext: Image(image))
    )
    monkeypatch.setattr(text_mod, "rl", fake_rl)
    renderer = SimpleNamespace(
        canvas=SimpleNamespace(draw_text=Mock()), render_shaped_text=Mock()
    )
    service = Text()
    original_one = service.one
    monkeypatch.setattr(
        service,
        "one",
        lambda key, *a, **k: renderer
        if key == "@Renderer"
        else original_one(key, *a, **k),
        raising=False,
    )
    yield SimpleNamespace(
        text=service,
        rl=fake_rl,
        renderer=renderer,
        default=default,
        image=image,
        registry=registry,
    )
    fake_rl.UnloadFont.side_effect = None
    for item in registry.group(Text):
        item.destroy()


def test_text_draw_render_and_measure(env) -> None:
    env.text.set_template("base", "default", size=16)
    env.text["base"].draw("hello", pos=(1, 2), color=(255, 0, 0, 255), font_size=20)
    assert env.renderer.canvas.draw_text.call_args.kwargs["text"] == "hello"
    env.text.render(
        "world",
        pos=(3, 4),
        color=(255, 255, 255, 255),
        pass_name="ui",
        z=1,
        layer=2,
    )
    shaped = env.renderer.render_shaped_text.call_args.args[0]
    assert shaped.offsets_xy.shape[0] == len("world")
    assert shaped.texture is env.text.get_font().texture
    assert env.text.measure("abc", font_size=16) == (27, 16)


def test_text_loads_fonts_and_templates_from_json_config(tmp_path, env, monkeypatch) -> None:
    import plyunit.utils.io as io_mod
    from plyunit.utils.vfs_uri import compute_content_hash

    config = {
        "fonts": {
            "main": {"path": "vfs://main.ttf"},
            "missing_path": {},
            "bitmap": {
                "path": "vfs://font.PNG",
                "color_key": [1, 2, 3, 4],
                "first_char": 65,
            },
        },
        "templates": {"title": {"font": "main", "spacing": 1, "size": 24}},
    }
    path = tmp_path / "font.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    io_mod.set_asset_root(tmp_path)
    try:
        env.text.load("vfs://font.json")
    finally:
        io_mod.reset_io_state()
    assert isinstance(env.text.get_font("main"), Font)
    assert isinstance(env.text.get_font("bitmap"), Font)
    assert env.text.get_template("title") == TemplateText("main", 1.0, 24)
    assert not env.text._registry.has("missing_path")
    expected = b"FONTBYTES:vfs://main.ttf"
    _ = compute_content_hash(expected)
    env.rl.LoadFontFromMemory.assert_called_once_with(
        b".ttf", expected, len(expected), 32, None, 0
    )
    env.rl.LoadFontFromImage.assert_called_once_with(env.image, (1, 2, 3, 4), 65)
    env.rl.UnloadImage.assert_called_once_with(env.image)


def test_config_reader_is_injectable_without_creating_a_font_wrapper(env) -> None:
    reader = Mock(return_value={"templates": {"hud": {"font": "default", "size": 14}}})
    other = Text(tags={"hud"}, config_reader=reader)
    other.load("vfs://hud.json")
    reader.assert_called_once_with("vfs://hud.json")
    assert other.get_template("hud") == TemplateText("default", None, 14)
    assert other.tags == {"service", "text", "hud"}


def test_missing_config_logs_and_keeps_existing_templates(env, caplog) -> None:
    reader = Mock(return_value=None)
    other = Text(config_reader=reader)
    other.set_template("base", "default", size=16)
    before = other.get_template("base")
    other.load("vfs://missing.json")
    assert other.get_template("base") is before
    assert "Failed to load config" in caplog.text


@pytest.mark.parametrize(
    "config", [{"fonts": []}, {"templates": []}, {"fonts": {"bad": []}}]
)
def test_malformed_config_sections_raise_actionable_errors(env, config) -> None:
    other = Text(config_reader=Mock(return_value=config))
    with pytest.raises(ValueError, match="mapping"):
        other.load("vfs://bad.json")


def test_reloading_font_invalidates_old_handle_shapes_and_glyph_cache(env) -> None:
    old = env.text.load_font("vfs://first.ttf", asset_id="main")
    env.text.set_template("title", "main", spacing=0, size=16)
    env.text["title"]
    first_shape = env.text.shape("AA")
    assert env.text._glyph_index_caches[f"main:{old.generation}"] == {65: 0}
    raw = _fake_font(tex_id=10, advance=12)
    env.rl.LoadFontFromMemory.side_effect = None
    env.rl.LoadFontFromMemory.return_value = raw
    previous_raw = old.raw_font
    replacement = env.text.load_font("vfs://second.ttf", asset_id="main", replace=True)
    env.rl.UnloadFont.assert_called_once_with(previous_raw)
    assert old.raw_font is None and not old._valid
    assert env.text._shape_cache._store == {}
    assert "main" not in env.text._glyph_index_caches
    second_shape = env.text.shape("AA")
    assert second_shape is not first_shape
    assert second_shape.texture is replacement.texture
    assert second_shape.texture.texture_id != first_shape.texture.texture_id
    assert second_shape.total_width == 24


def test_default_font_fallback_on_failed_load_keeps_previous_font_and_shape(
    env,
) -> None:
    previous = env.text.load_font("vfs://first.ttf", asset_id="main")
    env.text.set_template("title", "main", size=16, spacing=0)
    shape = env.text["title"].shape("AA")
    env.rl.LoadFontFromMemory.side_effect = None
    env.rl.LoadFontFromMemory.return_value = env.default
    with pytest.raises(OSError, match="returned the default font"):
        env.text.load_font("vfs://missing.ttf", asset_id="main", replace=True)
    assert env.text.get_font("main") is previous
    assert previous._valid
    assert env.text.shape("AA") is shape
    env.rl.UnloadFont.assert_not_called()
    assert env.default.texture.id == 1


def test_invalid_loaded_font_is_released_without_replacing_previous_font(env) -> None:
    previous = env.text.load_font("vfs://first.ttf", asset_id="main")
    invalid = _fake_font(tex_id=9, base_size=0)
    env.rl.LoadFontFromMemory.side_effect = None
    env.rl.LoadFontFromMemory.return_value = invalid
    with pytest.raises(OSError, match="failed to load font"):
        env.text.load_font("vfs://bad.ttf", asset_id="main", replace=True)
    env.rl.UnloadFont.assert_called_once_with(invalid)
    assert env.text.get_font("main") is previous


def test_zero_id_font_is_released_when_default_is_also_unavailable(env) -> None:
    invalid = _fake_font(tex_id=0)
    env.rl.LoadFontFromMemory.side_effect = None
    env.rl.LoadFontFromMemory.return_value = invalid
    env.rl.GetFontDefault.return_value = _fake_font(tex_id=0, base_size=0)
    with pytest.raises(OSError, match="failed to load font"):
        env.text.load_font("vfs://bad.ttf", asset_id="main")
    env.rl.UnloadFont.assert_called_once_with(invalid)
    assert not env.text._registry.has("main")


def test_new_font_is_released_when_previous_font_unload_fails(env) -> None:
    previous = env.text.load_font("vfs://first.ttf", asset_id="main")
    new_raw = _fake_font(tex_id=9)
    env.rl.LoadFontFromMemory.side_effect = None
    env.rl.LoadFontFromMemory.return_value = new_raw
    previous_raw = previous.raw_font

    def unload(raw):
        if raw is previous_raw:
            raise RuntimeError("cannot release previous")

    env.rl.UnloadFont.side_effect = unload
    with pytest.raises(RuntimeError, match="cannot release previous"):
        env.text.load_font("vfs://second.ttf", asset_id="main", replace=True)
    assert env.rl.UnloadFont.call_args.args[0] is new_raw
    assert env.text.get_font("main") is previous
    assert previous._valid


def test_handle_creation_failure_releases_loaded_font(env, monkeypatch) -> None:
    raw = _fake_font(tex_id=9)
    env.rl.LoadFontFromMemory.side_effect = None
    env.rl.LoadFontFromMemory.return_value = raw
    monkeypatch.setattr(Font, "from_raw", Mock(side_effect=RuntimeError("wrap failed")))
    with pytest.raises(RuntimeError, match="wrap failed"):
        env.text.load_font("vfs://main.ttf", asset_id="main")
    env.rl.UnloadFont.assert_called_once_with(raw)
    assert not env.text._registry.has("main")


def test_bitmap_image_is_released_when_font_creation_raises(env) -> None:
    env.rl.LoadFontFromImage.side_effect = RuntimeError("invalid bitmap")
    with pytest.raises(RuntimeError, match="invalid bitmap"):
        env.text.load_font(
            "vfs://font.PNG", asset_id="bitmap", color_key=(1, 2, 3, 4), first_char=65
        )
    env.rl.UnloadImage.assert_called_once_with(env.image)
    assert not env.text._registry.has("bitmap")


def test_invalid_bitmap_image_is_released_before_font_creation(env) -> None:
    env.rl.IsImageValid.return_value = False
    with pytest.raises(OSError, match="bitmap font image"):
        env.text.load_font(
            "vfs://font.png", asset_id="bitmap", color_key=(1, 2, 3, 4), first_char=65
        )
    env.rl.LoadFontFromImage.assert_not_called()
    env.rl.UnloadImage.assert_called_once_with(env.image)


def test_pre_window_default_font_is_not_cached_and_recovers_after_setup(env) -> None:
    env.text.set_template("base", "default", size=16)
    env.text["base"]
    invalid = _fake_font(tex_id=0, base_size=0)
    env.rl.GetFontDefault.return_value = invalid
    with pytest.raises(RuntimeError, match="initialize the window first"):
        env.text.shape("A")
    assert env.text._default_handle is None
    assert env.text._shape_cache._store == {}
    env.rl.GetFontDefault.return_value = env.default
    assert env.text.shape("A").total_width > 0
    assert env.text.get_font().raw_font is env.default


def test_default_font_refresh_invalidates_cached_shapes_and_glyph_indices(env) -> None:
    env.text.set_template("base", "default", size=16)
    env.text["base"]
    first_font = env.text.get_font()
    first_shape = env.text.shape("AA", spacing=0)
    env.default.baseSize = 0
    replacement = _fake_font(tex_id=9, advance=12)
    env.rl.GetFontDefault.return_value = replacement
    next_shape = env.text.shape("AA", spacing=0)
    assert next_shape is not first_shape
    assert next_shape.total_width == 24
    assert first_font.raw_font is None and not first_font._valid
    assert env.rl.GetGlyphIndex.call_count == 2
    env.rl.UnloadFont.assert_not_called()


def test_custom_font_access_does_not_require_fetching_default_font(env) -> None:
    font = env.text.load_font("vfs://main.ttf", asset_id="main")
    env.text.set_template("title", "main", size=16, spacing=0)
    env.rl.GetFontDefault.reset_mock()
    env.rl.GetFontDefault.side_effect = RuntimeError("default unavailable")
    assert env.text.get_font("main") is font
    assert env.text["title"].measure("AA") == (16, 16)
    env.rl.GetFontDefault.assert_not_called()


def test_template_preserves_requested_font_name_until_later_load(env) -> None:
    env.text.set_template("title", "later", size=16, spacing=0)
    with pytest.raises(KeyError, match="later"):
        env.text["title"].shape("AA")
    loaded = env.text.load_font("vfs://later.ttf", asset_id="later")
    second = env.text.shape("AA")
    assert second.texture is loaded.texture
    assert env.text.get_template("title").font_name == "later"


def test_unload_fonts_never_unloads_or_mutates_default_and_clears_caches(env) -> None:
    default = env.text.get_font()
    custom = env.text.load_font("vfs://main.ttf", asset_id="main")
    custom_raw = custom.raw_font
    env.text.set_template("base", "default", size=16)
    env.text["base"].shape("AA")
    env.text.set_template("title", "main", size=16, spacing=0)
    env.text["title"].shape("AA")
    env.text.unload_fonts()
    env.text.unload_fonts()
    env.rl.UnloadFont.assert_called_once_with(custom_raw)
    assert env.default.texture.id == 1
    assert env.default.baseSize == 16
    assert custom.raw_font is None and not custom._valid
    assert default.raw_font is None and not default._valid
    assert env.text._glyph_index_caches == {}
    assert env.text._shape_cache._store == {}
    assert env.text._registry.slot_count == 0
    with pytest.raises(KeyError, match="main"):
        env.text.shape("AA")


def test_unload_fonts_attempts_other_resources_and_preserves_failures_for_retry(
    env,
) -> None:
    first = env.text.load_font("vfs://first.ttf", asset_id="first")
    second = env.text.load_font("vfs://second.ttf", asset_id="second")
    first_raw = first.raw_font

    def unload(raw):
        if raw is first_raw:
            raise RuntimeError("first failed")

    env.rl.UnloadFont.side_effect = unload
    with pytest.raises(ExceptionGroup, match="failed to unload fonts") as caught:
        env.text.unload_fonts()
    assert len(caught.value.exceptions) == 1
    assert env.text.get_font("first") is first
    assert first._valid
    assert second.raw_font is None and not second._valid
    assert env.rl.UnloadFont.call_count == 2
    env.rl.UnloadFont.side_effect = None
    env.text.unload_fonts()
    assert first.raw_font is None


def test_destroy_without_an_app_unloads_fonts_and_unregisters_service(env) -> None:
    custom = env.text.load_font("vfs://main.ttf", asset_id="main")
    env.text.destroy()
    assert custom.raw_font is None
    assert not env.registry.contains(env.text)
    env.rl.UnloadFont.assert_called_once()


def test_registry_detach_releases_font_resources(env) -> None:
    app = ServiceUnit(name="TestApp")
    env.registry.activate_app(app)
    custom = env.text.load_font("vfs://main.ttf", asset_id="main")
    env.registry.unregister(env.text)
    assert custom.raw_font is None
    env.rl.UnloadFont.assert_called_once()


def test_shape_cache_is_bounded_and_refreshes_lru_recency(env) -> None:
    env.text.set_template("base", "default", size=16)
    env.text["base"]
    env.text._shape_cache = ShapeCache(maxsize=2)
    first = env.text.shape("A")
    second = env.text.shape("B")
    assert env.text.shape("A") is first
    env.text.shape("C")
    assert len(env.text._shape_cache._store) == 2
    assert env.text.shape("A") is first
    assert env.text.shape("B") is not second
    assert len(env.text._shape_cache._store) == 2


def test_shape_cache_can_be_disabled_and_rejects_negative_capacity(env) -> None:
    env.text.set_template("base", "default", size=16)
    env.text["base"]
    env.text._shape_cache = ShapeCache(maxsize=0)
    assert env.text.shape("A") is not env.text.shape("A")
    assert env.text._shape_cache._store == {}
    with pytest.raises(ValueError, match="capacity"):
        ShapeCache(maxsize=-1)


def test_text_renderer_lifecycle_align_measure_and_submit() -> None:
    from unittest.mock import MagicMock

    from plyunit.core.units.node_unit import NodeUnit
    from plyunit.rendering.render_context import RenderContext
    from plyunit.services.text.components.text_renderer import TextRenderer

    shaped = SimpleNamespace(total_width=100.0, total_height=20.0)
    text_svc = SimpleNamespace(
        shape_for=MagicMock(return_value=shaped),
        get_font=MagicMock(return_value=SimpleNamespace(asset_id="ui", generation=1)),
    )
    node = NodeUnit(name="label")
    node.transform.set_position(10.0, 20.0)
    node.transform.recalc_world(None)
    node.transform.reset_interpolation()
    node.one = MagicMock(  # type: ignore[method-assign]
        side_effect=lambda ref: text_svc if ref == "@Text" else SimpleNamespace(alpha=1.0)
    )

    tr = TextRenderer(
        "Hello",
        font_name="ui",
        font_size=16.0,
        spacing=1.0,
        align="center",
        valign="middle",
    )
    node.add_component(tr)
    tr.on_start()

    assert tr.text == "Hello"
    assert tr.font_size == 16.0
    assert tr.spacing == 1.0
    assert tr.measure() == (100.0, 20.0)
    # Cached on second call
    assert tr.measure() == (100.0, 20.0)
    text_svc.shape_for.assert_called_once()

    bounds = tr.get_render_bounds()
    assert bounds == pytest.approx((-40.0, 10.0, 100.0, 20.0))

    # Align right / bottom + rotation + use_interpolation=False
    tr.align = "right"
    tr.valign = "bottom"
    tr.use_interpolation = False
    node.transform.set_rotation(90.0)
    node.transform.recalc_world(None)
    node.transform.reset_interpolation()
    rbounds = tr.get_render_bounds()
    assert rbounds is not None

    renderer = MagicMock()
    tr.render_submit(renderer)
    renderer.render_shaped_text.assert_called_once()

    renderer.reset_mock()
    ctx = RenderContext(
        pass_name="ui",
        state_id=2,
        y_sort=False,
        y_sort_origin=0.0,
        screen_space=True,
        render_transform=SimpleNamespace(position=(5.0, 6.0), scale=(1.0, 1.0), rotation=0.0),
    )
    tr.render_submit(renderer, ctx)
    renderer.render_shaped_text.assert_called_once()

    renderer.reset_mock()
    tr.render_submit_fast(
        renderer,
        SimpleNamespace(position=(3.0, 4.0), scale=(1.0, 1.0), rotation=0.0),
        pass_name="ui",
        state_id=2,
        y_sort=False,
        y_sort_origin=0.0,
        screen_space=True,
    )
    renderer.render_shaped_text.assert_called_once()

    # Mutate style and text
    tr.text = "World"
    tr.font_size = 24.0
    tr.spacing = 2.0
    tr.set_style(font_name="mono", template_name="title", font_size=28.0, spacing=0.5)
    assert tr._dirty is True
    tr.set_style(font=SimpleNamespace(id=1))  # type: ignore[arg-type]
    assert tr._font_name is None

    # Empty text & invisible
    tr.text = ""
    assert tr.measure() == (0.0, 0.0)
    assert tr.get_render_bounds() is None
    renderer.reset_mock()
    tr.render_submit(renderer)
    tr.render_submit_fast(
        renderer,
        SimpleNamespace(position=(0.0, 0.0), scale=(1.0, 1.0), rotation=0.0),
        pass_name="ui",
        state_id=0,
        y_sort=False,
        y_sort_origin=0.0,
        screen_space=True,
    )
    renderer.render_shaped_text.assert_not_called()

    tr.text = "Again"
    tr.visible = False
    assert tr.get_render_bounds() is None
    tr.render_submit(renderer)
    tr.render_submit_fast(
        renderer,
        SimpleNamespace(position=(0.0, 0.0), scale=(1.0, 1.0), rotation=0.0),
        pass_name="ui",
        state_id=0,
        y_sort=False,
        y_sort_origin=0.0,
        screen_space=True,
    )
    renderer.render_shaped_text.assert_not_called()


def test_text_renderer_on_start_validation() -> None:
    from plyunit.services.text.components.text_renderer import TextRenderer

    with pytest.raises(ValueError, match="template_name, font_name, or font"):
        TextRenderer("hi").on_start()
    with pytest.raises(ValueError, match="font_size"):
        TextRenderer("hi", font_name="ui").on_start()


def test_text_renderer_detached_unit_guard(env) -> None:
    from unittest.mock import Mock

    from plyunit.services.text.components.text_renderer import TextRenderer

    env.text.set_template("base", "default", size=16)
    tr = TextRenderer("hello", template_name="base")
    tr._text_service = env.text
    tr._shaped = env.text["base"].shape("hello")
    assert tr.unit is None
    assert tr.get_render_bounds() is None
    renderer = Mock()
    tr.render_submit(renderer)
    renderer.render_shaped_text.assert_not_called()
