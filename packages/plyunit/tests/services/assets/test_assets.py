"""Dedicated resource handles, image editing, and upload failure regressions."""

from __future__ import annotations

import importlib
from dataclasses import FrozenInstanceError
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from asset_fakes import FakeGPU, FakeImages, RawImage
from raylib.enums import TextureFilter, TextureWrap

from plyunit.handler import Font, Image, RenderTexture, Shader, Texture2D
from plyunit.services.assets import Assets
from plyunit.services.assets.schemas import TextureProperty


def test_image_handle_reads_live_size_and_format() -> None:
    raw = RawImage(8, 4)
    image = Image(raw)
    assert isinstance(image, Image)
    raw.width, raw.height, raw.format = 4, 8, 3
    assert (image.width, image.height, image.format_id) == (4, 8, 3)


def test_render_texture_attachment_is_cached_and_raw_accessor_is_safe(
    gpu: FakeGPU,
) -> None:
    raw = gpu.texture("target", 32, 16).raw_texture
    target = RenderTexture(SimpleNamespace(texture=raw))
    assert isinstance(target, RenderTexture)
    assert target.raw_texture is raw
    assert target.texture is target.texture
    assert target.texture.raw_texture is raw
    assert (target.width, target.height) == (32, 16)
    with pytest.raises(FrozenInstanceError):
        target.raw_render_texture = None


def test_shader_exposes_only_canonical_fields() -> None:
    raw = object()
    first = Shader.from_raw(raw)
    second = Shader.from_raw(raw)
    assert isinstance(first, Shader)
    assert first.raw_shader is raw
    first.locations["time"] = 4
    assert second.locations == {}
    assert first is not second
    assert not hasattr(first, "raw")
    assert not hasattr(first, "_locations")


def test_font_exposes_canonical_resource_and_stable_borrowed_atlas(
    manager: Assets, gpu: FakeGPU,
) -> None:
    raw_texture = gpu.texture("font-atlas", 32, 16).raw_texture
    raw_font = SimpleNamespace(texture=raw_texture, baseSize=16, glyphCount=96)
    font = Font.from_raw(raw_font, texture_id="font:default")
    assert isinstance(font, Font)
    assert font.raw_font is raw_font
    assert font.base_size == 16
    assert font.glyph_count == 96
    assert isinstance(font.texture, Texture2D)
    assert font.texture is font.texture
    assert font.texture.raw_texture is raw_texture
    assert font.texture.texture_id == font.texture.parent_id == "font:default"
    assert font.texture.source_rect == (0.0, 0.0, 32.0, 16.0)
    assert (font.texture.width, font.texture.height) == (32, 16)
    with pytest.raises(ValueError, match="borrowed"):
        manager.store_texture("font-atlas", font.texture)
    assert gpu.unloaded == []


@pytest.mark.parametrize("property_name", ["texture", "base_size", "glyph_count"])
def test_released_font_rejects_resource_access(
    gpu: FakeGPU, property_name: str,
) -> None:
    raw_texture = gpu.texture("font-atlas", 32, 16).raw_texture
    raw_font = SimpleNamespace(texture=raw_texture, baseSize=16, glyphCount=96)
    font = Font.from_raw(raw_font)
    font._valid = False
    font.raw_font = None
    with pytest.raises(ValueError, match="released"):
        getattr(font, property_name)
    assert raw_font.texture is raw_texture
    assert not raw_texture.unloaded


def test_texture_settings_respect_explicit_false() -> None:
    defaults = TextureProperty(mipmap=True, srgb=True, premultiply_alpha=True)
    prop = TextureProperty.from_dict(
        {"mipmap": False, "srgb": False, "premultiply_alpha": False}, default=defaults
    )
    assert (prop.mipmap, prop.srgb, prop.premultiply_alpha) == (False, False, False)
    assert defaults.mipmap and defaults.srgb and defaults.premultiply_alpha
    assert prop is not defaults


def test_texture_settings_round_trip_and_inheritance() -> None:
    defaults = TextureProperty(
        filter=TextureFilter.TEXTURE_FILTER_TRILINEAR,
        wrap=TextureWrap.TEXTURE_WRAP_MIRROR_REPEAT,
    )
    inherited = TextureProperty.from_dict({"srgb": False}, default=defaults)
    assert inherited.filter is TextureFilter.TEXTURE_FILTER_TRILINEAR
    assert inherited.wrap is TextureWrap.TEXTURE_WRAP_MIRROR_REPEAT
    assert defaults.to_dict()["filter"] == "trilinear"
    assert defaults.to_dict()["wrap"] == "mirror_repeat"
    assert TextureProperty.from_dict(defaults.to_dict()) == defaults

    from_ints = TextureProperty.from_dict(
        {
            "filter": int(TextureFilter.TEXTURE_FILTER_BILINEAR),
            "wrap": int(TextureWrap.TEXTURE_WRAP_MIRROR_CLAMP),
        }
    )
    assert from_ints.filter is TextureFilter.TEXTURE_FILTER_BILINEAR
    assert from_ints.wrap is TextureWrap.TEXTURE_WRAP_MIRROR_CLAMP

    from_full_names = TextureProperty.from_dict(
        {"filter": "texture_filter_point", "wrap": "TEXTURE_WRAP_REPEAT"}
    )
    assert from_full_names.filter is TextureFilter.TEXTURE_FILTER_POINT
    assert from_full_names.wrap is TextureWrap.TEXTURE_WRAP_REPEAT
    assert TextureProperty.from_dict(from_full_names.to_dict()) == from_full_names


@pytest.mark.parametrize(
    "settings",
    [
        {"filter": "nearest"},
        {"filter": "linear"},
        {"filter": "unknown"},
        {"filter": True},
        {"filter": 99},
        {"filter": -1},
        {"wrap": "mirror"},
        {"wrap": "unknown"},
        {"wrap": False},
        {"wrap": 99},
        {"color_key": [0, 0]},
        {"color_key": [256, 0, 0, 0]},
    ],
)
def test_invalid_texture_settings_fail_explicitly(settings: dict) -> None:
    with pytest.raises(ValueError):
        TextureProperty.from_dict(settings)


@pytest.mark.parametrize(
    "bad_prop",
    [
        TextureProperty(filter="point"),  # type: ignore[arg-type]
        TextureProperty(filter=True),  # type: ignore[arg-type]
        TextureProperty(filter=99),
        TextureProperty(wrap="clamp"),  # type: ignore[arg-type]
        TextureProperty(wrap=False),  # type: ignore[arg-type]
        TextureProperty(wrap=99),
    ],
)
def test_invalid_runtime_texture_property_fails_serialization_and_validation(
    manager: Assets, bad_prop: TextureProperty
) -> None:
    with pytest.raises(ValueError):
        bad_prop.to_dict()
    with pytest.raises(ValueError):
        manager.set_default_texture(bad_prop)


def test_texture_validation_uses_raylib_enums_and_ints(
    manager: Assets, gpu: FakeGPU
) -> None:
    for filter_mode in TextureFilter:
        for wrap_mode in TextureWrap:
            manager.load_from_image(
                f"{filter_mode.name}-{wrap_mode.name}",
                Image(RawImage(8, 4)),
                texture=TextureProperty(
                    filter=filter_mode, wrap=wrap_mode, mipmap=True
                ),
            )
    manager.load_from_image(
        "raw-ints",
        Image(RawImage(8, 4)),
        texture=TextureProperty(filter=1, wrap=3, mipmap=False),
    )
    assert len(gpu.textures) == len(TextureFilter) * len(TextureWrap) + 1
    assert [call[0] for call in gpu.calls[:4]] == [
        "upload",
        "mipmaps",
        "filter",
        "wrap",
    ]
    filter_calls = [call[2] for call in gpu.calls if call[0] == "filter"]
    wrap_calls = [call[2] for call in gpu.calls if call[0] == "wrap"]
    assert filter_calls[-1] == 1
    assert wrap_calls[-1] == 3


def test_file_loading_prepares_and_releases_cpu_image(
    manager: Assets, images: FakeImages, tmp_path: Path
) -> None:
    (tmp_path / "hero.png").write_bytes(b"PNG")
    manager.set_default_texture(TextureProperty(premultiply_alpha=True))
    manager.load_asset("vfs://hero.png")
    assert images.filters == [{"replace_color": ((0, 0, 0, 255), (0, 0, 0, 0))}]
    assert images.alpha == [{"premultiply": True}]
    assert len(images.unloaded) == 1


def test_staged_upload_does_not_prepare_caller_pixels(
    manager: Assets, images: FakeImages
) -> None:
    image = Image(RawImage(8, 4))
    manager.load_from_image(
        "staged", image, texture=TextureProperty(premultiply_alpha=True)
    )
    assert not image.raw_image.unloaded
    assert images.filters == [] and images.alpha == []
    manager.load_from_image("owned", image, take_ownership=True)
    assert image.raw_image.unloaded


@pytest.mark.parametrize("take_ownership", [True, False])
def test_upload_setup_failure_reclaims_vram_and_respects_cpu_ownership(
    manager: Assets, images: FakeImages, gpu: FakeGPU, take_ownership: bool
) -> None:
    gpu.filter_error = True
    image = Image(RawImage(8, 4))
    with pytest.raises(RuntimeError, match="filter failed"):
        manager.load_from_image("broken", image, take_ownership=take_ownership)
    assert len(gpu.unloaded) == 1
    assert image.raw_image.unloaded is take_ownership
    assert manager.all_assets == {}


def test_invalid_gpu_upload_is_not_cached(manager: Assets, gpu: FakeGPU) -> None:
    gpu.upload_valid = False
    image = Image(RawImage(8, 4))
    with pytest.raises(ValueError, match="upload texture"):
        manager.load_from_image("broken", image, take_ownership=True)
    assert image.raw_image.unloaded
    assert len(gpu.unloaded) == 1
    assert manager.all_assets == {}


def test_failed_decode_preserves_previous_asset(
    manager: Assets, images: FakeImages, gpu: FakeGPU, tmp_path: Path
) -> None:
    manager.store_texture("hero", gpu.texture("old", 8, 8))
    old = manager["hero"]
    images.decode_valid = False
    (tmp_path / "hero.png").write_bytes(b"BAD")
    with pytest.raises(ValueError):
        manager.load_asset("vfs://hero.png", replace=True)
    assert manager["hero"] is old
    assert gpu.unloaded == []
    assert len(images.unloaded) == 1


def test_memory_loading_normalizes_suffix_and_releases_image(
    manager: Assets, images: FakeImages
) -> None:
    manager.load_from_memory("embedded", b"png", "PNG")
    assert images.memory == [(b"png", ".png")]
    assert images.created[-1].unloaded
    with pytest.raises(ValueError, match="empty"):
        manager.load_from_memory("empty", b"", ".png")


def test_solid_color_upload_preserves_color_without_color_key(
    manager: Assets, images: FakeImages
) -> None:
    manager.create_solid_color("solid", 8, 4, (0, 0, 0, 255))
    assert manager["solid"].source_rect == (0.0, 0.0, 8.0, 4.0)
    assert images.filters == []
    assert images.created[-1].unloaded
    with pytest.raises(ValueError):
        manager.create_solid_color("empty", 0, 4, (0, 0, 0, 0))


def test_copy_and_update_region_keep_dedicated_handles(
    manager: Assets, images: FakeImages, gpu: FakeGPU
) -> None:
    manager.store_texture("sheet", gpu.texture("sheet", 16, 16))
    manager._registry.register_sub_asset(
        "sheet",
        "tile",
        manager["sheet"].derive(
            texture_id="sheet#tile",
            parent_id="sheet",
            source_rect=(4.0, 4.0, 8.0, 8.0),
            sub_asset="tile",
        ),
    )
    image = manager.copy_image("sheet#tile")
    assert isinstance(image, Image)
    assert (image.width, image.height) == (8, 8)
    assert not image.raw_image.unloaded
    manager.update_from_image("sheet#tile", image)
    call = gpu.calls[-1]
    assert call[0] == "update"
    assert call[1] is manager["sheet"].raw_texture
    assert call[2] == (4.0, 4.0, 8.0, 8.0)
    assert call[3] == image.raw_image.data
    assert not image.raw_image.unloaded
    image.unload()


@pytest.mark.parametrize("mode", ["crop", "invalid"])
def test_failed_readback_releases_cpu_image(
    manager: Assets, images: FakeImages, gpu: FakeGPU, mode: str
) -> None:
    manager.store_texture("sheet", gpu.texture("sheet", 16, 16))
    manager._registry.register_sub_asset(
        "sheet",
        "tile",
        manager["sheet"].derive(
            texture_id="sheet#tile",
            parent_id="sheet",
            source_rect=(4.0, 4.0, 8.0, 8.0),
            sub_asset="tile",
        ),
    )
    images.crop_error = mode == "crop"
    images.readback_valid = mode != "invalid"
    with pytest.raises((RuntimeError, ValueError)):
        manager.copy_image("sheet#tile")
    assert images.created[-1].unloaded


@pytest.mark.parametrize(
    "raw", [RawImage(7, 8), RawImage(8, 8, format=3), RawImage(8, 8, valid=False)]
)
def test_update_rejects_incompatible_or_invalid_pixels(
    manager: Assets, gpu: FakeGPU, raw: RawImage
) -> None:
    manager.store_texture("asset", gpu.texture("asset", 8, 8))
    with pytest.raises(ValueError):
        manager.update_from_image("asset", Image(raw))
    assert not any(call[0] == "update" for call in gpu.calls)


def _patch_handler_rl(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    module = importlib.import_module("plyunit.handler")
    native = MagicMock()
    native.ffi.addressof.side_effect = lambda x: x
    native.WHITE = (255, 255, 255, 255)
    monkeypatch.setattr(module, "rl", native)
    return native


def test_image_constructors_queries_and_blit(monkeypatch: pytest.MonkeyPatch) -> None:
    native = _patch_handler_rl(monkeypatch)
    loaded_raw = RawImage(12, 8, "disk")
    mem_raw = RawImage(6, 4, "mem")
    tex_raw = RawImage(16, 16, "gpu")
    color_raw = RawImage(4, 4, "solid")
    copy_raw = RawImage(4, 4, "copy")
    native.LoadImage.return_value = loaded_raw
    native.LoadImageFromMemory.return_value = mem_raw
    native.LoadImageFromTexture.return_value = tex_raw
    native.GenImageColor.return_value = color_raw
    native.ImageCopy.return_value = copy_raw
    native.IsImageValid.return_value = True
    native.GetImageColor.return_value = SimpleNamespace(r=10, g=20, b=30, a=255)
    native.GetImageAlphaBorder.return_value = SimpleNamespace(
        x=1, y=2, width=3, height=4
    )

    from_disk = Image.load("hero.png")
    native.LoadImage.assert_called_once_with(b"hero.png")
    assert from_disk.raw_image is loaded_raw

    from_mem = Image.from_memory(b"pngdata", ".png")
    native.LoadImageFromMemory.assert_called_once_with(b".png", b"pngdata", 7)
    assert from_mem.raw_image is mem_raw

    gpu_tex = Texture2D.from_raw(SimpleNamespace(id=1, width=16, height=16, format=7))
    from_tex = Image.from_texture(gpu_tex)
    native.LoadImageFromTexture.assert_called_once_with(gpu_tex.raw_texture)
    assert from_tex.raw_image is tex_raw

    solid = Image.gen_color(4, 4, (1, 2, 3, 255))
    native.GenImageColor.assert_called_once_with(4, 4, (1, 2, 3, 255))
    assert solid.raw_image is color_raw
    assert solid.is_valid() is True
    assert solid.get_color(1, 2) == (10, 20, 30, 255)
    assert solid.get_alpha_border(0.5) == (1.0, 2.0, 3.0, 4.0)

    cloned = solid.copy()
    native.ImageCopy.assert_called_once_with(color_raw)
    assert cloned.raw_image is copy_raw

    solid.blit(from_disk, (2, 3))
    native.ImageDrawImageRec.assert_called_once_with(
        color_raw, loaded_raw, (0, 0, 12, 8), (2, 3), native.WHITE
    )

    solid.unload()
    native.UnloadImage.assert_called_once_with(color_raw)


def test_image_operations_run_in_documented_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    native = _patch_handler_rl(monkeypatch)
    raw = RawImage(8, 4)
    mask = Image(RawImage(8, 4))
    image = Image(raw)

    image.transform(
        crop_rect=(0, 0, 4, 4),
        resize=(16, 8),
        flip_h=True,
        flip_v=True,
        rotate_deg=450,
        to_pot=True,
    )
    image_calls = [call for call in native.method_calls if call[0].startswith("Image")]
    assert [call[0] for call in image_calls] == [
        "ImageCrop",
        "ImageResize",
        "ImageFlipHorizontal",
        "ImageFlipVertical",
        "ImageRotateCW",
        "ImageToPOT",
    ]
    for call in image_calls:
        assert call.args[0] is raw

    native.reset_mock()
    image.apply_filters(
        replace_color=((0, 0, 0, 255), (0, 0, 0, 0)),
        tint=(255, 255, 255, 255),
        invert=True,
        brightness=2,
        contrast=3,
        grayscale=True,
        blur=1,
    )
    image_calls = [call for call in native.method_calls if call[0].startswith("Image")]
    assert [call[0] for call in image_calls] == [
        "ImageColorReplace",
        "ImageColorTint",
        "ImageColorInvert",
        "ImageColorBrightness",
        "ImageColorContrast",
        "ImageColorGrayscale",
        "ImageBlurGaussian",
    ]

    native.reset_mock()
    image.apply_alpha(
        premultiply=True,
        clear_threshold=0.1,
        crop_threshold=0.2,
        mask_image=mask,
    )
    image_calls = [call for call in native.method_calls if call[0].startswith("Image")]
    assert [call[0] for call in image_calls] == [
        "ImageAlphaPremultiply",
        "ImageAlphaClear",
        "ImageAlphaCrop",
        "ImageAlphaMask",
    ]
    native.ImageAlphaMask.assert_called_once_with(raw, mask.raw_image)


@pytest.mark.parametrize(
    ("rotate_deg", "operation"),
    [
        (-90, "ImageRotateCCW"),
        (270, "ImageRotateCCW"),
        (45, "ImageRotate"),
    ],
)
def test_image_rotation_modes(
    monkeypatch: pytest.MonkeyPatch, rotate_deg: int, operation: str
) -> None:
    native = _patch_handler_rl(monkeypatch)
    Image(RawImage(8, 4)).transform(rotate_deg=rotate_deg)
    assert [
        call[0] for call in native.method_calls if call[0].startswith("Image")
    ] == [operation]


@pytest.mark.parametrize(
    "mode, operation",
    [
        ("nn", "ImageResizeNN"),
        ("canvas", "ImageResizeCanvas"),
        ("bilinear", "ImageResize"),
    ],
)
def test_image_resize_modes(
    monkeypatch: pytest.MonkeyPatch, mode: str, operation: str
) -> None:
    native = _patch_handler_rl(monkeypatch)
    Image(RawImage(8, 4)).transform(resize=(16, 8), resize_mode=mode)
    assert [
        call[0] for call in native.method_calls if call[0].startswith("Image")
    ] == [operation]


def test_image_rejects_invalid_dimensions_and_resize_mode(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    native = _patch_handler_rl(monkeypatch)
    with pytest.raises(ValueError, match="positive"):
        Image.gen_color(0, 4)
    with pytest.raises(ValueError, match="positive"):
        Image(RawImage(8, 4)).transform(resize=(0, 8))
    with pytest.raises(ValueError, match="resize mode"):
        Image(RawImage(8, 4)).transform(
            resize=(16, 8), resize_mode="unknown"  # type: ignore[arg-type]
        )
    assert [
        call for call in native.method_calls if call[0].startswith("Image")
    ] == []


def test_put_failure_unloads_uploaded_texture(
    manager: Assets, images: FakeImages, gpu: FakeGPU, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _boom(*_args, **_kwargs) -> Texture2D:
        raise RuntimeError("cache insert failed")

    monkeypatch.setattr(manager, "_make_handle", _boom)

    with pytest.raises(RuntimeError, match="cache insert failed"):
        manager.load_from_memory("mem_fail", b"png", ".png")
    assert len(gpu.unloaded) == 1

    with pytest.raises(RuntimeError, match="cache insert failed"):
        manager.load_from_image("img_fail", Image(RawImage(4, 4)), take_ownership=True)
    assert len(gpu.unloaded) == 2

    (tmp_path / "file_fail.png").write_bytes(b"FILEPNG")
    with pytest.raises(RuntimeError, match="cache insert failed"):
        manager.load_asset("vfs://file_fail.png")
    assert len(gpu.unloaded) == 3
