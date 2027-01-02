from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

import pytest

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.errors import AssetError  # noqa: E402
from scripts.core.models.texture_params import TextureParams  # noqa: E402
from scripts.services.assets import AssetEntry, AssetService  # noqa: E402


@dataclass
class _FakeHandle:
    texture_id: str
    parent_id: str | None = None
    source_rect: tuple[float, float, float, float] = (0.0, 0.0, 16.0, 16.0)


def test_request_change_id_standalone_and_errors(tmp_path: Path) -> None:
    svc = AssetService(tmp_path)
    svc._textures["player"] = _FakeHandle("player")  # type: ignore[assignment]
    svc._texture_owners[42] = "player"
    svc._config_paths["player"] = tmp_path / "player.json"
    svc._configs["player"] = AssetEntry(
        image_path=tmp_path / "player.png",
        config_path=tmp_path / "player.json",
        type="image",
        texture=TextureParams(),
        name="player",
    )

    with pytest.raises(AssetError, match="empty"):
        svc.request_change_id("player", "   ")
    with pytest.raises(AssetError, match="does not exist"):
        svc.request_change_id("missing", "hero")

    svc.request_change_id("player", "hero")
    assert "player" not in svc._textures
    assert svc._textures["hero"].texture_id == "hero"
    assert svc._texture_owners[42] == "hero"
    assert svc._config_paths["hero"] == tmp_path / "player.json"
    assert svc.get_config_for("hero") is not None
    assert svc.get_config_for("player") is None

    # Duplicate target rejected
    svc._textures["enemy"] = _FakeHandle("enemy")  # type: ignore[assignment]
    with pytest.raises(AssetError, match="already in use"):
        svc.request_change_id("hero", "enemy")


def test_request_change_id_updates_spritesheet_children_and_regions(
    tmp_path: Path,
) -> None:
    svc = AssetService(tmp_path)
    svc._textures["sheet"] = _FakeHandle("sheet")  # type: ignore[assignment]
    svc._textures["sheet_0"] = _FakeHandle("sheet_0", parent_id="sheet")  # type: ignore[assignment]
    svc._regions["sheet"] = {"sheet_0"}
    svc._sheet_regions["sheet"] = {"sheet_0"}
    svc._sheet_region_order["sheet"] = ["sheet_0"]
    svc._region_sheets["sheet_0"] = "sheet"
    svc._configs["sheet"] = AssetEntry(
        image_path=tmp_path / "sheet.png",
        config_path=tmp_path / "sheet.json",
        type="spritesheet",
        texture=TextureParams(),
        name="sheet",
    )

    svc.request_change_id("sheet", "atlas_main")
    assert "atlas_main" in svc._regions
    assert svc._textures["sheet_0"].parent_id == "atlas_main"
    assert svc._region_sheets["sheet_0"] == "atlas_main"

    svc.request_change_id("sheet_0", "hero_idle")
    assert "hero_idle" in svc._regions["atlas_main"]
    assert "hero_idle" in svc._sheet_regions["atlas_main"]
    assert svc._sheet_region_order["atlas_main"] == ["hero_idle"]
    assert svc._region_sheets["hero_idle"] == "atlas_main"


def test_try_get_asset_warns_once_and_resets_on_refresh_or_load(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    svc = AssetService(tmp_path)
    caplog.set_level("WARNING", logger="scripts.services.assets")

    assert svc.try_get_asset("") is None
    assert caplog.records == []

    for _ in range(10):
        assert svc.try_get_asset("Water_C") is None
    warnings = [r for r in caplog.records if "Water_C" in r.message]
    assert len(warnings) == 1
    assert warnings[0].levelname == "WARNING"
    assert all(r.levelname != "ERROR" for r in caplog.records)

    # Refresh / reset clears cache so a still-missing asset warns once again
    svc.reset_missing_cache()
    caplog.clear()
    assert svc.try_get_asset("Water_C") is None
    assert svc.try_get_asset("Water_C") is None
    assert len([r for r in caplog.records if "Water_C" in r.message]) == 1

    # clear_all also resets cache
    svc.clear_all()
    caplog.clear()
    assert svc.try_get_asset("Water_C") is None
    assert len(caplog.records) == 1

    # load_from_scan resets cache as well
    from scripts.core.models.scan_types import ScanResult

    svc.load_from_scan(ScanResult())
    caplog.clear()
    assert svc.try_get_asset("Water_C") is None
    assert len(caplog.records) == 1

    # Once present in cache, returns handle immediately and clears missing entry
    fake = _FakeHandle("Water_C")
    svc._textures["Water_C"] = fake  # type: ignore[assignment]
    assert svc.try_get_asset("Water_C") is fake
    assert "Water_C" not in svc._missing_ids

    # Rename clears old/new missing entries
    svc._missing_ids.add("Water_New")
    svc._missing_logged.add("Water_New")
    svc.request_change_id("Water_C", "Water_New")
    assert "Water_New" not in svc._missing_ids
    assert "Water_New" not in svc._missing_logged


def test_texture_params_round_trip() -> None:
    from scripts.core.models.texture_params import TextureFilterMode, TextureWrapMode
    from scripts.services.assets import (
        texture_params_from_property,
        texture_property_from_params,
    )

    params = TextureParams(
        filter=TextureFilterMode.BILINEAR,
        wrap=TextureWrapMode.REPEAT,
        mipmap=True,
        srgb=True,
        premultiply_alpha=True,
        color_key=(1, 2, 3, 255),
    )
    prop = texture_property_from_params(params)
    back = texture_params_from_property(prop)
    assert back == params


def test_set_assets_root_and_build_image_document(tmp_path: Path) -> None:
    svc = AssetService(tmp_path)
    assert svc.set_assets_root("assets") is False

    svc.root = tmp_path
    assert svc.set_assets_root("assets") is True
    assert svc.set_assets_root("assets") is False

    with pytest.raises(AssetError, match="not found"):
        svc.build_image_document("missing")

    svc._textures["hero"] = _FakeHandle("hero")  # type: ignore[assignment]
    svc._configs["hero"] = AssetEntry(
        image_path=tmp_path / "hero.png",
        config_path=None,
        type="image",
        texture=TextureParams(),
        name="hero",
    )
    doc = svc.build_image_document("hero")
    assert doc.asset_id == "hero"
    assert doc.asset_name == "hero"


def test_sync_image_document_skips_colliding_and_empty_regions(tmp_path: Path) -> None:
    from scripts.core.models.asset_document import ImageDocument
    from scripts.core.models.document import DocumentKind

    class _FakeRoot:
        def __init__(self, tex_id: str, parent_id: str | None = None) -> None:
            self.texture_id = tex_id
            self.parent_id = parent_id or tex_id
            self.source_rect = (0.0, 0.0, 32.0, 32.0)
            self.raw_texture = type("Raw", (), {"id": 10})()
            self._is_root = self.parent_id == tex_id

        def derive(
            self,
            *,
            texture_id: str,
            parent_id: str,
            source_rect: tuple[float, float, float, float],
        ) -> _FakeRoot:
            r = _FakeRoot(texture_id, parent_id)
            r.source_rect = source_rect
            return r

    svc = AssetService(tmp_path)
    root = _FakeRoot("sheet")
    svc._textures["sheet"] = root  # type: ignore[assignment]
    svc._textures["other"] = _FakeRoot("other")  # type: ignore[assignment]

    doc = ImageDocument(
        kind=DocumentKind.IMAGE,
        asset_id="sheet",
        image_path=tmp_path / "sheet.png",
        config_path=tmp_path / "sheet.json",
        asset_type="spritesheet",
        texture_property=TextureParams(),
        asset_name="sheet",
    )
    doc.regions.extend(
        [
            root.derive(texture_id="", parent_id="sheet", source_rect=(0, 0, 8, 8)),
            root.derive(
                texture_id="sheet", parent_id="sheet", source_rect=(0, 0, 8, 8)
            ),
            root.derive(
                texture_id="other", parent_id="sheet", source_rect=(0, 0, 8, 8)
            ),
            root.derive(
                texture_id="valid_frame", parent_id="sheet", source_rect=(0, 0, 8, 8)
            ),
        ]
    )

    svc.sync_image_document(doc)
    assert svc.get_region_ids("sheet") == {"valid_frame"}
    assert [r.texture_id for r in svc.get_regions("sheet")] == ["valid_frame"]
    assert svc.get_regions("nope") == []
    assert svc.get_texture_sheet_id("valid_frame") == "sheet"
    assert svc.is_asset_id_exists("valid_frame") is True
    assert "valid_frame" in svc.list_texture_ids()
    assert "sheet" not in svc.list_texture_ids()


def test_request_change_id_noop_and_atlas_page(tmp_path: Path) -> None:
    svc = AssetService(tmp_path)
    svc._textures["atlas"] = _FakeHandle("atlas")  # type: ignore[assignment]
    svc._atlases.add("atlas")
    svc._configs["atlas"] = AssetEntry(
        image_path=tmp_path / "atlas.png",
        config_path=None,
        type="image",
        texture=TextureParams(),
        name="atlas",
    )
    gen_before = svc.generation
    svc.request_change_id("atlas", "atlas")
    assert svc.generation == gen_before

    svc.request_change_id("atlas", "atlas2")
    assert "atlas2" in svc._atlases
    assert "atlas" not in svc._atlases
    assert svc.generation == gen_before + 1


def test_reload_asset_texture_flows_and_errors(tmp_path: Path) -> None:
    from unittest.mock import MagicMock, patch

    class _Raw:
        def __init__(self, tid: int) -> None:
            self.id = tid

    class _Root:
        def __init__(
            self,
            tex_id: str,
            raw_id: int,
            parent_id: str | None = None,
            source_rect: tuple[float, float, float, float] = (0.0, 0.0, 16.0, 16.0),
        ) -> None:
            self.texture_id = tex_id
            self.parent_id = parent_id or tex_id
            self.source_rect = source_rect
            self.raw_texture = _Raw(raw_id)
            self._is_root = self.parent_id == tex_id

        def derive(
            self,
            *,
            texture_id: str,
            parent_id: str,
            source_rect: tuple[float, float, float, float],
        ) -> _Root:
            return _Root(texture_id, self.raw_texture.id, parent_id, source_rect)

    svc = AssetService(tmp_path)
    with pytest.raises(KeyError, match="not found"):
        svc.reload_asset_texture("missing", TextureParams())

    img = tmp_path / "hero.png"
    img.write_bytes(b"png")
    old_root = _Root("hero", 1)
    old_child = _Root("hero_0", 1, parent_id="hero", source_rect=(0, 0, 8, 8))
    svc._textures["hero"] = old_root  # type: ignore[assignment]
    svc._textures["hero_0"] = old_child  # type: ignore[assignment]
    svc._texture_owners[svc._texture_key(old_root.raw_texture)] = "hero"
    svc._regions["hero"] = {"hero_0"}
    svc._sheet_regions["hero"] = {"hero_0"}
    svc._configs["hero"] = AssetEntry(
        image_path=img,
        config_path=None,
        type="image",
        texture=TextureParams(),
        name="hero",
    )

    # Non-root fails
    svc._configs["hero_0"] = AssetEntry(
        image_path=img,
        config_path=None,
        type="image",
        texture=TextureParams(),
        name="hero_0",
    )
    with pytest.raises(ValueError, match="not a standalone root"):
        svc.reload_asset_texture("hero_0", TextureParams())

    # Missing file fails
    img.unlink()
    with pytest.raises(FileNotFoundError):
        svc.reload_asset_texture("hero", TextureParams())

    # Valid reload replaces root, re-derives child, unloads old texture (and tolerates unload error)
    img.write_bytes(b"png")
    new_root = _Root("hero", 2)
    with (
        patch.object(svc, "_texture_from_file", return_value=new_root),
        patch.object(svc, "_unload_texture", side_effect=RuntimeError("gpu")),
    ):
        result = svc.reload_asset_texture("hero", TextureParams())
    assert result is new_root
    assert svc._textures["hero_0"].raw_texture.id == 2


def test_preview_image_and_texture_lifecycle(tmp_path: Path) -> None:
    from unittest.mock import MagicMock, patch

    svc = AssetService(tmp_path)
    with pytest.raises(KeyError):
        svc.load_asset_preview_image("missing")

    img_path = tmp_path / "p.png"
    svc._configs["p"] = AssetEntry(
        image_path=img_path,
        config_path=None,
        type="image",
        texture=TextureParams(),
        name="p",
    )
    with pytest.raises(FileNotFoundError):
        svc.load_asset_preview_image("p")

    img_path.write_bytes(b"x")
    bad_img = MagicMock()
    bad_img.is_valid.return_value = False
    with patch("scripts.services.assets.service.Image.load", return_value=bad_img):
        with pytest.raises(ValueError, match="Failed to decode"):
            svc.load_asset_preview_image("p")
    bad_img.unload.assert_called_once()

    good_img = MagicMock()
    good_img.is_valid.return_value = True
    good_img.copy.return_value = MagicMock()
    with patch("scripts.services.assets.service.Image.load", return_value=good_img):
        assert svc.load_asset_preview_image("p") is good_img

    # create_preview_texture
    with pytest.raises(ValueError, match="invalid"):
        svc.create_preview_texture(bad_img, "p")

    fake_preview = _FakeHandle("p")
    with patch.object(
        svc, "_texture_from_owned_image", return_value=fake_preview
    ) as mock_make:
        assert svc.create_preview_texture(good_img, "p") is fake_preview
        assert (
            svc.create_preview_texture(good_img, "p", texture=TextureParams())
            is fake_preview
        )
        assert mock_make.call_count == 2

    # update_preview_params
    prev = MagicMock()
    prev.raw_texture = MagicMock()
    with (
        patch.object(svc, "_apply_texture_params") as mock_apply,
        patch(
            "scripts.services.assets.service.replace",
            side_effect=lambda obj, metadata: (obj, metadata),
        ),
    ):
        svc.update_preview_params(prev, TextureParams())
        mock_apply.assert_called_once()

    # unload_preview_texture
    svc.unload_preview_texture(None)
    with patch.object(svc, "_unload_texture", side_effect=RuntimeError("boom")):
        svc.unload_preview_texture(prev)


def test_load_from_scan_configs_and_standalone_images(tmp_path: Path) -> None:
    import json
    from unittest.mock import patch

    from scripts.core.models.scan_types import ScanEntry, ScanResult

    svc = AssetService(tmp_path)
    img_ok = tmp_path / "ok.png"
    img_ok.write_bytes(b"png")
    img_standalone = tmp_path / "alone.png"
    img_standalone.write_bytes(b"png")

    cfg_ok = tmp_path / "ok.json"
    cfg_ok.write_text(
        json.dumps({"id": "ok_id", "image_path": "ok.png", "type": "image"}),
        encoding="utf-8",
    )
    cfg_no_img_key = tmp_path / "no_key.json"
    cfg_no_img_key.write_text(json.dumps({"name": "bad"}), encoding="utf-8")
    cfg_missing_file = tmp_path / "missing.json"
    cfg_missing_file.write_text(
        json.dumps({"image_path": "nope.png"}), encoding="utf-8"
    )
    cfg_bad_json = tmp_path / "corrupt.json"
    cfg_bad_json.write_text("{bad", encoding="utf-8")

    scan = ScanResult(
        images=[
            ScanEntry(path=img_ok, relative="ok.png", suffix=".png"),
            ScanEntry(path=img_standalone, relative="alone.png", suffix=".png"),
        ],
        image_configs=[
            ScanEntry(path=cfg_ok, relative="ok.json", suffix=".json"),
            ScanEntry(path=cfg_no_img_key, relative="no_key.json", suffix=".json"),
            ScanEntry(
                path=cfg_missing_file, relative="missing.json", suffix=".json"
            ),
            ScanEntry(path=cfg_bad_json, relative="corrupt.json", suffix=".json"),
        ],
    )

    with (
        patch.object(svc, "load_from_dict") as mock_dict,
        patch.object(svc, "load_asset") as mock_asset,
    ):
        svc.load_from_scan(scan)

    mock_dict.assert_called_once()
    mock_asset.assert_called_once_with("alone.png")
    assert "ok_id" in svc._configs
    assert "alone" in svc._configs
    # Failed configs are moved to scan.json_files
    assert len(scan.image_configs) == 1
    assert len(scan.json_files) == 3

    # Lookup by path
    assert (
        svc.get_asset_id_by_path(
            ScanEntry(path=cfg_ok, relative="ok.json", suffix=".json")
        )
        == "ok_id"
    )
    assert (
        svc.get_asset_id_by_path(
            ScanEntry(
                path=img_standalone.resolve(), relative="alone.png", suffix=".png"
            )
        )
        == "alone"
    )
    assert (
        svc.get_asset_id_by_path(
            ScanEntry(path=tmp_path / "none.png", relative="none.png", suffix=".png")
        )
        is None
    )
    # unload_asset drops config entry
    svc.unload_asset("alone")
    assert svc.get_config_for("alone") is None


def test_staged_load_multi_frame_prune_and_path_index(tmp_path: Path) -> None:
    import json
    import time
    from unittest.mock import MagicMock, patch

    from scripts.core.models.scan_types import ScanEntry, ScanResult

    class _FakeRaw:
        def __init__(self, tid: int) -> None:
            self.id = tid

    @dataclass
    class _FakeRoot:
        texture_id: str
        raw_id: int
        parent_id: str | None = None
        source_rect: tuple[float, float, float, float] = (0.0, 0.0, 32.0, 32.0)

        def __post_init__(self) -> None:
            if self.parent_id is None:
                self.parent_id = self.texture_id
            self.raw_texture = _FakeRaw(self.raw_id)
            self._is_root = self.parent_id == self.texture_id
            self._owns_texture = self._is_root

        def derive(
            self,
            *,
            texture_id: str,
            parent_id: str,
            source_rect: tuple[float, float, float, float],
        ) -> _FakeRoot:
            return _FakeRoot(texture_id, self.raw_texture.id, parent_id, source_rect)

    svc = AssetService(tmp_path)
    # Seed a stale asset that should be pruned on reason="refresh"
    stale_root = _FakeRoot("stale", 99)
    svc._textures["stale"] = stale_root  # type: ignore[assignment]
    svc._texture_owners[99] = "stale"
    svc._configs["stale"] = AssetEntry(
        image_path=tmp_path / "stale.png",
        config_path=None,
        type="image",
        texture=TextureParams(),
        name="stale",
    )
    svc._index_asset_paths("stale", tmp_path / "stale.png", None)

    sheet_img = tmp_path / "sheet.png"
    sheet_img.write_bytes(b"png")
    alone_img = tmp_path / "alone.png"
    alone_img.write_bytes(b"png")
    sheet_cfg = tmp_path / "sheet.json"
    sheet_cfg.write_text(
        json.dumps(
            {
                "id": "sheet",
                "image_path": "sheet.png",
                "type": "spritesheet",
                "regions": {"frame0": [0, 0, 16, 16]},
            }
        ),
        encoding="utf-8",
    )
    bad_cfg = tmp_path / "bad.json"
    bad_cfg.write_text(json.dumps({"name": "no_img"}), encoding="utf-8")

    scan = ScanResult(
        images=[
            ScanEntry(path=sheet_img, relative="sheet.png", suffix=".png"),
            ScanEntry(path=alone_img, relative="alone.png", suffix=".png"),
        ],
        image_configs=[
            ScanEntry(path=sheet_cfg, relative="sheet.json", suffix=".json"),
            ScanEntry(path=bad_cfg, relative="bad.json", suffix=".json"),
        ],
    )

    def _make_cpu_img(_data: bytes, _suffix: str) -> MagicMock:
        img = MagicMock()
        img.is_valid.return_value = True
        img.width = 32
        img.height = 32
        return img

    next_id = {"v": 1}

    def _fake_upload(_img: object, asset_id: str, _prop: object) -> _FakeRoot:
        tid = next_id["v"]
        next_id["v"] += 1
        return _FakeRoot(asset_id, tid)

    gen_before = svc.generation
    with (
        patch(
            "scripts.services.assets._staged_loader.Image.from_memory",
            side_effect=_make_cpu_img,
        ),
        patch.object(svc, "_upload", side_effect=_fake_upload),
        patch.object(svc, "_unload_texture"),
    ):
        total = svc.start_staged_load(scan, reason="refresh")
        assert total == 4
        assert svc.has_staged_load is True

        progress = None
        deadline = time.monotonic() + 3.0
        while time.monotonic() < deadline:
            progress = svc.pump_staged_load(budget_ms=0.0)
            if progress.finished:
                break
            time.sleep(0.01)

    assert progress is not None and progress.finished is True
    assert progress.done == 4
    assert progress.failed_configs_changed is True
    assert svc.generation == gen_before + 1
    assert "stale" not in svc._textures
    assert "sheet" in svc._textures
    assert "frame0" in svc._textures
    assert "alone" in svc._textures
    assert bad_cfg in [e.path for e in scan.json_files]
    assert bad_cfg not in [e.path for e in scan.image_configs]
    assert (
        svc.get_asset_id_by_path(
            ScanEntry(path=sheet_cfg, relative="sheet.json", suffix=".json")
        )
        == "sheet"
    )
    assert (
        svc.get_asset_id_by_path(
            ScanEntry(path=alone_img, relative="alone.png", suffix=".png")
        )
        == "alone"
    )

    # Rename updates O(1) path index
    svc.request_change_id("alone", "hero")
    assert (
        svc.get_asset_id_by_path(
            ScanEntry(path=alone_img, relative="alone.png", suffix=".png")
        )
        == "hero"
    )

    # Cancel drains and unloads any queued CPU images
    from scripts.services.assets._staged_loader import DecodedStandaloneAsset

    unloaded: list[str] = []
    fake_cpu = MagicMock()
    fake_cpu.unload.side_effect = lambda: unloaded.append("u")
    assert svc.start_staged_load(ScanResult(), reason="open") == 0

    with (
        patch(
            "scripts.services.assets._staged_loader.Image.from_memory",
            side_effect=_make_cpu_img,
        ),
        patch.object(svc, "_upload", side_effect=_fake_upload),
    ):
        svc.start_staged_load(
            ScanResult(
                images=[ScanEntry(path=alone_img, relative="alone.png", suffix=".png")]
            ),
            reason="open",
        )
        assert svc._staged_loader is not None
        svc._staged_loader._queue.put(
            DecodedStandaloneAsset(
                entry=ScanEntry(path=alone_img, relative="alone.png", suffix=".png"),
                image_path=alone_img.resolve(),
                asset_id="queued",
                prop=svc._texture_default,
                image=fake_cpu,
            )
        )
        svc.cancel_staged_load(wait=True)
    assert svc.has_staged_load is False
    assert unloaded == ["u"]

