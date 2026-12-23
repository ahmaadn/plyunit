from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from plyunit.services.tilemap import parse_map_config  # noqa: E402
from scripts.core.errors import MapSchemaError  # noqa: E402
from scripts.core.models.map_document import (  # noqa: E402
    LayerMetaModel,
    MapDocument,
    MapObjectModel,
    TilePhysicsModel,
    TilesetEntryModel,
    default_box_shape,
)
from scripts.services.map_io_service import (  # noqa: E402
    bake_and_write_map,
    build_raw_map_dict,
    load_map_document,
)


@pytest.mark.parametrize("encoding", ["base64_zlib", "csv", "array"])
def test_map_io_roundtrip_all_encodings_and_parse_map_config(
    tmp_path: Path, encoding: str
) -> None:
    doc = MapDocument.new_empty()
    doc.settings.encoding = encoding
    doc.settings.tile_size = (16, 24)
    doc.settings.chunk_size = 4
    doc.layers["2"] = LayerMetaModel(name="Decor", physics_enabled=False, opacity=0.5)
    doc.tilesets[1] = TilesetEntryModel(
        gid=1,
        asset_id="ground",
        physics=TilePhysicsModel(
            layer=1, mask=0xFFFF, shape=default_box_shape(16, 24), friction=0.7
        ),
    )
    doc.tilesets[2] = TilesetEntryModel(gid=2, asset_id="flower", physics=None)
    doc.objects.append(
        MapObjectModel(
            type="spawn", world_x=32.0, world_y=48.0, properties={"ok": True}
        )
    )
    doc.set_tile("1", 0, 0, 1)
    doc.set_tile("1", 1, 0, 1)
    doc.set_tile("2", 0, 0, 1)  # physics_enabled=False -> must NOT bake!

    raw = build_raw_map_dict(doc)
    # Chunk encoding omitted when None; physics omitted when None
    assert "encoding" not in raw["chunks"]["0,0"]
    assert "physics" not in raw["tilesets"]["2"]
    assert raw["version"] == "2.0"
    assert raw["settings"]["tile_size"] == [16, 24]

    target = tmp_path / f"map_{encoding}.json"
    baked = bake_and_write_map(raw, target)
    assert "0,0" in baked
    assert "1" in baked["0,0"]
    assert "2" not in baked["0,0"]

    # Merged 2 horizontal tiles at 16x24 -> 32x24 box!
    bodies = baked["0,0"]["1"]["bodies"]
    assert len(bodies) == 1
    assert bodies[0]["shape"]["size"] == (32.0, 24.0)

    # Engine schema parser accepts saved file directly
    disk = json.loads(target.read_text(encoding="utf-8"))
    cfg = parse_map_config(disk)
    assert cfg.settings.tile_size == (16, 24)
    assert cfg.settings.encoding == encoding

    # Editor reload preserves everything
    loaded = load_map_document(target)
    assert loaded.settings.tile_size == (16, 24)
    assert loaded.get_tile("1", 0, 0) == 1
    assert loaded.get_tile("1", 1, 0) == 1
    assert loaded.get_tile("2", 0, 0) == 1
    assert loaded.layers["2"].physics_enabled is False
    assert loaded.layers["2"].opacity == pytest.approx(0.5)
    assert loaded.tilesets[2].physics is None
    assert loaded.objects[0].type == "spawn"


def test_map_io_raises_map_schema_error_on_corrupt_json(tmp_path: Path) -> None:
    bad = tmp_path / "bad.json"
    bad.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(MapSchemaError):
        load_map_document(bad)

    missing = tmp_path / "missing_settings.json"
    missing.write_text('{"version": "2.0"}', encoding="utf-8")
    with pytest.raises(MapSchemaError):
        load_map_document(missing)

    incomplete = tmp_path / "incomplete_settings.json"
    incomplete.write_text('{"settings": {"tile_size": [16, 16]}}', encoding="utf-8")
    with pytest.raises(MapSchemaError):
        load_map_document(incomplete)


def test_build_raw_map_dict_respects_clear_empty_chunks_flag(tmp_path: Path) -> None:
    from scripts.core.models.map_document import ChunkModel

    doc = MapDocument.new_empty()
    doc.settings.encoding = "array"
    doc.settings.chunk_size = 2
    doc.layers["2"] = LayerMetaModel(name="Top")
    # Mixed chunk: layer 1 all zero, layer 2 has one non-zero tile -> keep always
    doc.chunks["0,0"] = ChunkModel(
        chunk_x=0, chunk_y=0, layers={"1": [0, 0, 0, 0], "2": [0, 7, 0, 0]}
    )
    # Completely empty chunk with all-zero layer array
    doc.chunks["1,0"] = ChunkModel(chunk_x=1, chunk_y=0, layers={"1": [0, 0, 0, 0]})
    # Completely empty chunk with no layers
    doc.chunks["2,0"] = ChunkModel(chunk_x=2, chunk_y=0, layers={})

    raw_keep = build_raw_map_dict(doc, clear_empty_chunks=False)
    assert sorted(raw_keep["chunks"].keys()) == ["0,0", "1,0", "2,0"]
    assert raw_keep["chunks"]["1,0"]["layers"] == {"1": [0, 0, 0, 0]}
    assert raw_keep["chunks"]["2,0"]["layers"] == {}
    assert "1" in raw_keep["chunks"]["0,0"]["layers"]

    # Saved JSON with empty chunks still parses & reloads cleanly
    keep_path = tmp_path / "keep_empty.json"
    bake_and_write_map(raw_keep, keep_path)
    cfg_keep = parse_map_config(json.loads(keep_path.read_text(encoding="utf-8")))
    assert sorted(cfg_keep.chunks.keys()) == ["0,0", "1,0", "2,0"]
    reloaded_keep = load_map_document(keep_path)
    assert reloaded_keep.empty_chunk_keys() == ["1,0", "2,0"]

    raw_clear = build_raw_map_dict(doc, clear_empty_chunks=True)
    assert list(raw_clear["chunks"].keys()) == ["0,0"]
    assert list(raw_clear["chunks"]["0,0"]["layers"].keys()) == ["2"]
    assert raw_clear["chunks"]["0,0"]["layers"]["2"] == [0, 7, 0, 0]
    # Original in-memory doc stays intact
    assert sorted(doc.chunks.keys()) == ["0,0", "1,0", "2,0"]

    # Oversized array with non-zero GID only past chunk_size^2 must be omitted
    doc_over = MapDocument.new_empty()
    doc_over.settings.encoding = "array"
    doc_over.settings.chunk_size = 2
    doc_over.chunks["0,0"] = ChunkModel(
        chunk_x=0, chunk_y=0, layers={"1": [0, 0, 0, 0, 99]}
    )
    raw_over = build_raw_map_dict(doc_over, clear_empty_chunks=True)
    assert raw_over["chunks"] == {}
