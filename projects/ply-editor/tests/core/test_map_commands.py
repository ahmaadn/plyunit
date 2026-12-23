from __future__ import annotations

import sys
from pathlib import Path

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.commands.map_commands import (  # noqa: E402
    AddLayerCommand,
    AddObjectCommand,
    AddTilesetEntriesCommand,
    ClearEmptyChunksCommand,
    DeleteLayerCommand,
    DeleteObjectsCommand,
    MoveObjectsCommand,
    PaintTilesCommand,
    RemoveTilesetEntryCommand,
    RenameLayerCommand,
    SetTilePhysicsCommand,
    UpdateLayerMetaCommand,
    UpdateMapSettingsCommand,
    UpdateObjectCommand,
)
from scripts.core.history import History  # noqa: E402
from scripts.core.models.map_document import (  # noqa: E402
    ChunkModel,
    LayerMetaModel,
    MapDocument,
    MapObjectModel,
    TilePhysicsModel,
    TilesetEntryModel,
    default_box_shape,
)
from scripts.services.clipboard_service import ClipboardService  # noqa: E402


def test_paint_tiles_coalesce_and_cancel_noop() -> None:
    doc = MapDocument.new_empty()
    history = History()

    history.begin_gesture()
    history.execute(PaintTilesCommand(doc, {("1", 0, 0): (0, 2)}))
    history.execute(PaintTilesCommand(doc, {("1", 1, 0): (0, 2)}))
    history.execute(PaintTilesCommand(doc, {("1", 0, 0): (2, 0)}))
    history.end_gesture()

    assert history.undo_count == 1
    assert doc.get_tile("1", 0, 0) == 0
    assert doc.get_tile("1", 1, 0) == 2

    history.undo()
    assert doc.get_tile("1", 1, 0) == 0
    assert doc.total_tile_count() == 0
    assert doc.empty_chunk_keys() == ["0,0"]
    assert doc.prune_empty_chunks() == 1
    assert doc.chunks == {}


def test_layer_crud_and_rename_undo_redo() -> None:
    doc = MapDocument.new_empty()
    history = History()

    history.execute(AddLayerCommand(doc, "2", LayerMetaModel(name="Walls")))
    assert doc.active_layer_id == "2"
    doc.set_tile("2", 1, 1, 5)

    history.execute(RenameLayerCommand(doc, "2", "Walls", "Solid"))
    assert doc.layers["2"].name == "Solid"

    updated = doc.layers["2"].clone()
    updated.opacity = 0.5
    updated.physics_enabled = False
    history.execute(UpdateLayerMetaCommand(doc, "2", doc.layers["2"].clone(), updated))
    assert doc.layers["2"].opacity == 0.5
    assert doc.layers["2"].physics_enabled is False

    history.execute(DeleteLayerCommand(doc, "2"))
    assert "2" not in doc.layers
    assert doc.get_tile("2", 1, 1) == 0

    history.undo()
    assert "2" in doc.layers
    assert doc.get_tile("2", 1, 1) == 5


def test_tileset_and_physics_undo_redo() -> None:
    doc = MapDocument.new_empty()
    history = History()

    e1 = TilesetEntryModel(gid=1, asset_id="grass")
    e2 = TilesetEntryModel(gid=2, asset_id="wall")
    history.execute(AddTilesetEntriesCommand(doc, [e1, e2]))
    assert doc.active_gid == 1

    phys = TilePhysicsModel(
        layer=2,
        mask=7,
        shape=default_box_shape(16, 16),
        is_one_way=True,
        friction=0.8,
        restitution=0.1,
    )
    history.execute(SetTilePhysicsCommand(doc, 2, None, phys))
    assert doc.tilesets[2].physics is not None
    assert doc.tilesets[2].physics.is_one_way is True

    doc.set_tile("1", 0, 0, 2)
    history.execute(RemoveTilesetEntryCommand(doc, 2))
    assert 2 not in doc.tilesets
    assert doc.get_tile("1", 0, 0) == 0

    history.undo()
    assert 2 in doc.tilesets
    assert doc.get_tile("1", 0, 0) == 2


def test_object_crud_move_and_update() -> None:
    doc = MapDocument.new_empty()
    history = History()

    history.execute(
        AddObjectCommand(
            doc,
            MapObjectModel(
                type="spawn", world_x=10.0, world_y=20.0, properties={"id": 1}
            ),
        )
    )
    assert len(doc.objects) == 1
    assert doc.selected_object_indices == [0]

    history.begin_gesture()
    history.execute(MoveObjectsCommand(doc, {0: ((10.0, 20.0), (16.0, 24.0))}))
    history.execute(MoveObjectsCommand(doc, {0: ((16.0, 24.0), (32.0, 48.0))}))
    history.end_gesture()
    assert doc.objects[0].world_x == 32.0
    assert doc.objects[0].world_y == 48.0
    assert history.undo_count == 2

    updated = doc.objects[0].clone()
    updated.type = "player_spawn"
    updated.properties["team"] = "blue"
    history.execute(UpdateObjectCommand(doc, 0, doc.objects[0].clone(), updated))
    assert doc.objects[0].type == "player_spawn"
    assert doc.objects[0].properties["team"] == "blue"

    history.execute(DeleteObjectsCommand(doc, [0]))
    assert doc.objects == []
    history.undo()
    assert len(doc.objects) == 1


def test_settings_update_rechunks_safely() -> None:
    doc = MapDocument.new_empty()
    doc.settings.chunk_size = 4
    doc.set_tile("1", 5, 6, 3)

    new_s = doc.settings.clone()
    new_s.chunk_size = 8
    new_s.tile_size = (16, 24)

    history = History()
    history.execute(UpdateMapSettingsCommand(doc, doc.settings.clone(), new_s))
    assert doc.settings.chunk_size == 8
    assert doc.settings.tile_size == (16, 24)
    assert doc.get_tile("1", 5, 6) == 3

    history.undo()
    assert doc.settings.chunk_size == 4
    assert doc.settings.tile_size == (16, 16)
    assert doc.get_tile("1", 5, 6) == 3


def test_clipboard_tile_rect_and_objects() -> None:
    doc = MapDocument.new_empty()
    doc.set_tile("1", 0, 0, 1)
    doc.set_tile("1", 1, 0, 2)
    doc.objects.append(MapObjectModel(type="coin", world_x=16.0, world_y=32.0))

    cb = ClipboardService()
    assert cb.copy_tiles(doc, "1", (0, 0, 2, 1)) is True
    assert cb.has_tiles is True
    cmd_tiles = cb.paste_tiles_at(doc, 4, 2)
    assert cmd_tiles is not None
    cmd_tiles.execute()
    assert doc.get_tile("1", 4, 2) == 1
    assert doc.get_tile("1", 5, 2) == 2

    assert cb.copy_objects(doc, [0]) is True
    assert cb.has_objects is True
    cmd_objs = cb.paste_objects(doc)
    assert cmd_objs is not None
    cmd_objs.execute()
    assert len(doc.objects) == 2
    assert (doc.objects[1].world_x, doc.objects[1].world_y) == (32.0, 48.0)


def test_duplicate_layer_copies_tiles_and_undo_removes_them() -> None:
    doc = MapDocument.new_empty()
    doc.set_tile("1", 0, 0, 3)
    doc.set_tile("1", 2, 1, 5)
    history = History()

    meta = doc.layers["1"].clone()
    meta.name = "Ground Copy"
    history.execute(
        AddLayerCommand(doc, "2", meta, label="Duplicate Layer", copy_from_layer_id="1")
    )
    assert doc.get_tile("2", 0, 0) == 3
    assert doc.get_tile("2", 2, 1) == 5

    history.undo()
    assert "2" not in doc.layers
    assert doc.get_tile("2", 0, 0) == 0
    assert doc.get_tile("1", 0, 0) == 3


def test_commands_invalidate_stale_baked_physics() -> None:
    doc = MapDocument.new_empty()
    doc.tilesets[1] = TilesetEntryModel(
        gid=1,
        asset_id="wall",
        physics=TilePhysicsModel(shape=default_box_shape(16, 16)),
    )
    doc.set_tile("1", 0, 0, 1)
    doc.chunks["0,0"].baked_physics = {"1": {"bodies": [{"kind": "box"}]}}

    # PaintTilesCommand invalidates affected chunk/layer baked cache
    p_cmd = PaintTilesCommand(doc, {("1", 1, 0): (0, 1)})
    p_cmd.execute()
    assert "1" not in doc.chunks["0,0"].baked_physics

    # UpdateLayerMetaCommand invalidates when physics_enabled toggles
    doc.chunks["0,0"].baked_physics = {"1": {"bodies": [{"kind": "box"}]}}
    new_meta = doc.layers["1"].clone()
    new_meta.physics_enabled = False
    UpdateLayerMetaCommand(doc, "1", doc.layers["1"].clone(), new_meta).execute()
    assert "1" not in doc.chunks["0,0"].baked_physics

    # SetTilePhysicsCommand invalidates layers referencing that GID
    doc.chunks["0,0"].baked_physics = {"1": {"bodies": [{"kind": "box"}]}}
    SetTilePhysicsCommand(
        doc,
        1,
        doc.tilesets[1].physics.clone() if doc.tilesets[1].physics else None,
        None,
    ).execute()
    assert "1" not in doc.chunks["0,0"].baked_physics

    # UpdateMapSettingsCommand invalidates all baked caches on tile_size change
    doc.chunks["0,0"].baked_physics = {"1": {"bodies": [{"kind": "box"}]}}
    new_s = doc.settings.clone()
    new_s.tile_size = (16, 24)
    UpdateMapSettingsCommand(doc, doc.settings.clone(), new_s).execute()
    assert doc.chunks["0,0"].baked_physics == {}


def test_clear_empty_chunks_command_execute_undo_redo() -> None:
    doc = MapDocument.new_empty()
    doc.settings.tile_size = (16, 16)
    doc.settings.chunk_size = 2
    history = History()

    # Non-empty chunk (one zero layer + one populated layer)
    doc.chunks["0,0"] = ChunkModel(
        chunk_x=0, chunk_y=0, layers={"1": [0, 0, 0, 0], "2": [0, 4, 0, 0]}
    )
    # Completely empty chunks (one with all-zero array + stale metadata, one with {})
    doc.chunks["3,0"] = ChunkModel(
        chunk_x=3,
        chunk_y=0,
        layers={"1": [0, 0, 0, 0]},
        baked_physics={"1": {"bodies": []}},
    )
    doc._chunk_layer_revs["3,0"] = {"1": 7}
    doc.chunks["5,0"] = ChunkModel(chunk_x=5, chunk_y=0, layers={})
    doc.revision = 10

    assert doc.total_tile_count() == 1
    assert doc.map_world_bounds() == (0.0, 0.0, 32.0, 32.0)

    cmd = ClearEmptyChunksCommand(doc=doc)
    history.execute(cmd)
    assert cmd.cleared_count == 2
    assert list(doc.chunks.keys()) == ["0,0"]
    assert "3,0" not in doc._chunk_layer_revs
    assert doc.revision > 10
    assert doc.total_tile_count() == 1
    assert doc.map_world_bounds() == (0.0, 0.0, 32.0, 32.0)

    # No-op when nothing is empty
    rev_after_clear = doc.revision
    noop_cmd = ClearEmptyChunksCommand(doc=doc)
    noop_cmd.execute()
    assert noop_cmd.cleared_count == 0
    assert doc.revision == rev_after_clear

    # Undo restores empty chunks, layers, baked_physics, and layer revs
    history.undo()
    assert sorted(doc.chunks.keys()) == ["0,0", "3,0", "5,0"]
    assert doc.chunks["3,0"].baked_physics == {"1": {"bodies": []}}
    assert doc._chunk_layer_revs["3,0"] == {"1": 7}
    assert doc.total_tile_count() == 1
    assert doc.map_world_bounds() == (0.0, 0.0, 32.0, 32.0)

    # Redo clears them again
    history.redo()
    assert list(doc.chunks.keys()) == ["0,0"]
    assert cmd.cleared_count == 2
    assert "3,0" not in doc._chunk_layer_revs
    assert doc.map_world_bounds() == (0.0, 0.0, 32.0, 32.0)


def test_delete_and_undo_add_layer_preserve_empty_chunks() -> None:
    doc = MapDocument.new_empty()
    doc.settings.chunk_size = 2
    doc.layers["2"] = LayerMetaModel(name="Top")
    doc.chunks["0,0"] = ChunkModel(
        chunk_x=0,
        chunk_y=0,
        encoding="csv",
        layers={"1": [0, 0, 0, 0], "2": [1, 0, 0, 0]},
    )
    history = History()

    # DeleteLayerCommand keeps the now-empty chunk and preserves encoding + layer 1
    history.execute(DeleteLayerCommand(doc, "2"))
    assert "0,0" in doc.chunks
    assert doc.empty_chunk_keys() == ["0,0"]
    assert doc.chunks["0,0"].encoding == "csv"
    assert doc.chunks["0,0"].layers == {"1": [0, 0, 0, 0]}

    history.undo()
    assert doc.chunks["0,0"].encoding == "csv"
    assert sorted(doc.chunks["0,0"].layers.keys()) == ["1", "2"]
    assert doc.chunks["0,0"].layers["2"] == [1, 0, 0, 0]

    # AddLayerCommand.undo() does not destroy a pre-existing empty chunk
    doc2 = MapDocument.new_empty()
    doc2.settings.chunk_size = 2
    doc2.chunks["0,0"] = ChunkModel(
        chunk_x=0,
        chunk_y=0,
        encoding="csv",
        layers={"1": [0, 0, 0, 0]},
    )
    history2 = History()
    history2.execute(
        AddLayerCommand(doc2, "2", LayerMetaModel(name="Dup"), copy_from_layer_id="1")
    )
    history2.undo()
    assert "0,0" in doc2.chunks
    assert doc2.chunks["0,0"].encoding == "csv"
    assert doc2.chunks["0,0"].layers == {"1": [0, 0, 0, 0]}
