"""Loading, path containment, and configuration regression tests for Assets."""

from __future__ import annotations

import json
from pathlib import Path
from types import MappingProxyType

import pytest

from asset_fakes import FakeGPU, FakeImages
from plyunit.handler import Texture2D
from plyunit.services.assets import Assets
from plyunit.utils.paths import resolve_config_resource, resolve_inside
from plyunit.utils.vfs_uri import InvalidAssetURIError


def write_config(path: Path, data: dict) -> None:
    path.write_text(json.dumps(data), encoding="utf-8")


def test_asset_manager_all_assets_view(
    manager: Assets, images: FakeImages, gpu: FakeGPU
) -> None:
    assert isinstance(manager, Assets)
    manager.store_texture("asset", gpu.texture("asset", 8, 8))
    assert isinstance(manager["asset"], Texture2D)
    view = manager.all_assets
    with pytest.raises(TypeError):
        view["other"] = manager["asset"]
    manager.unload_asset("asset")
    assert manager.all_assets == {}


def test_asset_manager_load_asset_from_json_and_image(
    manager: Assets, images: FakeImages, tmp_path: Path
) -> None:
    image = tmp_path / "hero.png"
    image.write_bytes(b"HERO")
    config = tmp_path / "hero.json"
    write_config(
        config, {"id": "hero", "image_path": "hero.png", "texture": {"wrap": "clamp"}}
    )
    manager.load_asset("vfs://hero.json")
    assert len(images.memory) == 1
    assert images.memory[0][1] == ".png"
    assert manager["hero"].texture_id == "hero"
    assert manager.get_config_uri_for("hero") == "vfs://hero.json"
    standalone = tmp_path / "coin.png"
    standalone.write_bytes(b"COIN")
    manager.load_asset("vfs://coin.png")
    assert len(images.memory) == 2
    assert images.memory[1][1] == ".png"
    assert manager["coin"].source_rect == (0.0, 0.0, 100.0, 100.0)
    assert manager.get_config_uri_for("coin") is None


def test_asset_manager_load_spritesheet(
    manager: Assets, images: FakeImages, tmp_path: Path
) -> None:
    (tmp_path / "sheet.png").write_bytes(b"SHEET")
    config = tmp_path / "sheet.json"
    write_config(
        config,
        {
            "id": "sheet",
            "type": "spritesheet",
            "image_path": "sheet.png",
            "regions": {"tile": [0, 0, 16, 16]},
        },
    )
    manager.load_spritesheet("vfs://sheet.json")
    assert manager["sheet#tile"].raw_texture is manager["sheet"].raw_texture
    assert manager["sheet#tile"].parent_id == "sheet"
    assert manager.get_config_uri_for("sheet#tile") == "vfs://sheet.json"


@pytest.mark.parametrize(
    "regions",
    [
        {"tile": [0, 0, 16, 16]},
        {"tile": {"rect": [0, 0, 16, 16]}},
        {"tile": MappingProxyType({"rect": (0, 0, 16, 16)})},
        [{"name": "tile", "rect": [0, 0, 16, 16]}],
    ],
)
def test_asset_manager_loads_supported_region_formats(
    manager: Assets, tmp_path: Path, regions
) -> None:
    (tmp_path / "sheet.png").write_bytes(b"SHEET")
    manager.load_from_dict({
        "id": "sheet",
        "type": "spritesheet",
        "image_path": "sheet.png",
        "regions": regions,
    })
    assert manager["sheet#tile"].source_rect == (0.0, 0.0, 16.0, 16.0)
    assert manager["sheet#tile"].parent_id == "sheet"


@pytest.mark.parametrize(
    "region",
    [
        {},
        {"rect": None},
        {"rect": [0, 0, 16]},
        {"rect": [0, 0, "invalid", 16]},
        {"rect": [0, 0, float("nan"), 16]},
        {"rect": [0, 0, float("inf"), 16]},
    ],
)
def test_asset_manager_rejects_malformed_nested_region_before_upload(
    manager: Assets, images: FakeImages, gpu: FakeGPU, tmp_path: Path, region
) -> None:
    (tmp_path / "sheet.png").write_bytes(b"SHEET")
    with pytest.raises(ValueError):
        manager.load_from_dict({
            "id": "sheet",
            "type": "spritesheet",
            "image_path": "sheet.png",
            "regions": {"tile": region},
        })
    assert images.loaded == []
    assert gpu.upload_count == 0
    assert manager.all_assets == {}


def test_nested_sidecar_preserves_relative_subdirectories(
    manager: Assets, images: FakeImages, tmp_path: Path
) -> None:
    folder = tmp_path / "sprites"
    (folder / "frames").mkdir(parents=True)
    image = folder / "frames" / "sheet.png"
    image.write_bytes(b"NESTED")
    write_config(
        folder / "sheet.json", {"id": "sheet", "image_path": "frames/sheet.png"}
    )
    manager.load_asset("vfs://sprites/sheet.json")
    assert [ext for _, ext in images.memory] == [".png"]


def test_asset_root_path_has_priority(
    manager: Assets, images: FakeImages, tmp_path: Path
) -> None:
    (tmp_path / "sheet.png").write_bytes(b"ROOT")
    folder = tmp_path / "sprites"
    folder.mkdir()
    (folder / "sheet.png").write_bytes(b"SUB")
    write_config(folder / "sheet.json", {"id": "sheet", "image_path": "sheet.png"})
    manager.load_asset("vfs://sprites/sheet.json")
    assert [ext for _, ext in images.memory] == [".png"]


@pytest.mark.parametrize("method", ["load_asset", "load_spritesheet", "load_folder"])
def test_asset_manager_rejects_path_traversal(manager: Assets, method: str) -> None:
    with pytest.raises(InvalidAssetURIError):
        if method == "load_folder":
            manager.load_folder("vfs://../outside", allow_extensions=(".png",))
        else:
            getattr(manager, method)("vfs://../outside")


def test_config_image_and_context_must_stay_inside_base(
    manager: Assets, tmp_path: Path
) -> None:
    (tmp_path / "hero.png").write_bytes(b"HERO")
    with pytest.raises(InvalidAssetURIError):
        manager.load_from_dict({"id": "evil", "image_path": "../outside.png"})


def test_resolve_inside_normalizes_base(tmp_path: Path) -> None:
    folder = tmp_path / "data"
    folder.mkdir()
    assert resolve_inside(folder / ".." / "data", "image.png") == folder / "image.png"
    with pytest.raises(ValueError, match="escapes"):
        resolve_inside(folder, tmp_path / "outside.png")


def test_sidecar_path_cannot_escape_or_discard_components(tmp_path: Path) -> None:
    folder = tmp_path / "data"
    folder.mkdir()
    (folder / "image.png").touch()
    context = folder / "sheet.json"
    missing = resolve_config_resource(tmp_path, "missing/image.png", context)
    assert missing == tmp_path / "missing" / "image.png"
    with pytest.raises(ValueError, match="escapes"):
        resolve_config_resource(tmp_path, "../image.png", context)


def test_symlink_escape_is_rejected(manager: Assets, tmp_path: Path) -> None:
    outside = tmp_path.parent / f"{tmp_path.name}-outside.png"
    outside.write_bytes(b"OUTSIDE")
    link = tmp_path / "link.png"
    try:
        link.symlink_to(outside)
    except OSError:
        outside.unlink(missing_ok=True)
        pytest.skip("Windows symlink creation requires suitable privileges")
    try:
        with pytest.raises(ValueError, match="escapes"):
            manager.load_asset("vfs://link.png")
    finally:
        outside.unlink(missing_ok=True)


def test_load_from_dict_does_not_mutate_input(manager: Assets, tmp_path: Path) -> None:
    (tmp_path / "enemy.png").write_bytes(b"ENEMY")
    data = {"id": "enemy", "image_path": "enemy.png", "texture": {}}
    manager.load_from_dict(data)
    assert data == {"id": "enemy", "image_path": "enemy.png", "texture": {}}
    assert manager["enemy"].texture_id == "enemy"
    with pytest.raises(FileNotFoundError):
        manager.load_from_dict({"id": "ghost", "image_path": "ghost.png"})


def test_load_folder_processes_configs_once(
    manager: Assets, images: FakeImages, tmp_path: Path
) -> None:
    folder = tmp_path / "sprites"
    folder.mkdir()
    (folder / "hero.png").write_bytes(b"HERO")
    (folder / "coin.PNG").write_bytes(b"COIN")
    write_config(folder / "hero.json", {"id": "hero", "image_path": "hero.png"})
    write_config(folder / "animations.json", {"animations": {}})
    manager.load_folder("vfs://sprites", allow_extensions=(".png",))
    assert [ext for _, ext in images.memory] == [".png", ".png"]
    assert set(manager.all_assets) == {"hero", "sprites/coin"}
    with pytest.raises(FileNotFoundError):
        manager.load_folder("vfs://missing", allow_extensions=(".png",))


def test_load_folder_respects_extensions(manager: Assets, tmp_path: Path) -> None:
    (tmp_path / "hero.png").write_bytes(b"HERO")
    (tmp_path / "icon.bmp").write_bytes(b"BMP")
    manager.load_folder("vfs://", allow_extensions=[".bmp"])
    assert set(manager.all_assets) == {"icon"}
    manager.clear_all()
    manager.load_folder("vfs://", allow_extensions=[])
    assert manager.all_assets == {}


def test_missing_image_fails_before_decode(manager: Assets, images: FakeImages) -> None:
    with pytest.raises(FileNotFoundError):
        manager.load_asset("vfs://missing.png")
    assert images.loaded == []


def test_unload_region_does_not_free_parent(manager: Assets, gpu: FakeGPU) -> None:
    manager.store_texture("sheet", gpu.texture("sheet", 32, 32))
    manager._registry.register_sub_asset(
        "sheet",
        "tile",
        manager["sheet"].derive(
            texture_id="sheet#tile",
            parent_id="sheet",
            source_rect=(0.0, 0.0, 8.0, 8.0),
            sub_asset="tile",
        ),
    )
    manager.unload_asset("sheet#tile")
    manager.unload_asset("missing")
    assert manager.is_valid("sheet")
    assert gpu.unloaded == []


def test_destroy_unloads_each_owned_resource_once(
    manager: Assets, gpu: FakeGPU
) -> None:
    for name in ("hero", "coin"):
        manager.store_texture(name, gpu.texture(name, 8, 8))
    manager.destroy()
    manager.destroy()
    assert [raw.name for raw in gpu.unloaded] == ["hero", "coin"]
    assert manager.all_assets == {}
    assert manager._registry.sub_assets == {}
