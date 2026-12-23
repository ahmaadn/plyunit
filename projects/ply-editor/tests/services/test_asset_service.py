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
from scripts.services.asset_service import AssetEntry, AssetService  # noqa: E402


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
    caplog.set_level("WARNING", logger="scripts.services.asset_service")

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
