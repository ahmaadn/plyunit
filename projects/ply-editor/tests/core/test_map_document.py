from __future__ import annotations

import sys
from pathlib import Path

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core import limits  # noqa: E402
from scripts.core.models.document import DocumentKind  # noqa: E402
from scripts.core.models.map_document import (  # noqa: E402
    LayerMetaModel,
    MapDocument,
    flood_fill_cells,
    rect_cells,
)


def test_map_document_new_empty_defaults() -> None:
    doc = MapDocument.new_empty()
    assert doc.kind is DocumentKind.MAP
    assert doc.version == "2.0"
    assert doc.map_type == "orthogonal"
    assert doc.settings.tile_size == (16, 16)
    assert doc.settings.chunk_size == 16
    assert doc.settings.encoding == "base64_zlib"
    assert doc.settings.background_color == (20, 20, 30, 255)
    assert limits.LAYER_BASE in doc.layers
    assert doc.layers[limits.LAYER_BASE].name == "Ground"


def test_map_document_chunk_creation_pruning_and_nonsquare_coords() -> None:
    doc = MapDocument.new_empty()
    doc.settings.tile_size = (16, 24)
    doc.settings.chunk_size = 4

    assert doc.world_to_grid(32.0, 48.0) == (2, 2)
    assert doc.grid_to_world(2, 2) == (32.0, 48.0)

    # Zero write on empty cell creates no chunk
    assert doc.set_tile("1", 0, 0, 0) == 0
    assert doc.chunks == {}

    # Non-zero write creates chunk; clearing keeps empty chunk unless pruned
    assert doc.set_tile("1", -1, -1, 7) == 0
    assert "-1,-1" in doc.chunks
    assert doc.get_tile("1", -1, -1) == 7
    assert doc.total_tile_count() == 1
    assert doc.empty_chunk_keys() == []

    assert doc.set_tile("1", -1, -1, 0) == 7
    assert doc.total_tile_count() == 0
    assert "-1,-1" in doc.chunks
    assert doc.empty_chunk_keys() == ["-1,-1"]
    assert doc.empty_chunk_count() == 1
    assert doc.prune_empty_chunks() == 1
    assert doc.chunks == {}

    # Explicit prune_empty=True prunes immediately
    assert doc.set_tile("1", 0, 0, 3) == 0
    assert doc.set_tile("1", 0, 0, 0, prune_empty=True) == 3
    assert doc.chunks == {}


def test_map_document_empty_chunk_requires_all_layers_empty() -> None:
    from scripts.core.models.map_document import ChunkModel

    doc = MapDocument.new_empty()
    doc.settings.chunk_size = 2
    doc.chunks["0,0"] = ChunkModel(
        chunk_x=0, chunk_y=0, layers={"1": [0, 0, 0, 0], "2": [0, 5, 0, 0]}
    )
    doc.chunks["1,0"] = ChunkModel(
        chunk_x=1, chunk_y=0, layers={"1": [0, 0, 0, 0], "2": [0, 0, 0, 0]}
    )
    doc.chunks["2,0"] = ChunkModel(chunk_x=2, chunk_y=0, layers={})

    assert doc.empty_chunk_keys() == ["1,0", "2,0"]
    assert doc.empty_chunk_count() == 2
    assert doc.prune_empty_chunks() == 2
    assert list(doc.chunks.keys()) == ["0,0"]
    assert doc.get_tile("2", 1, 0) == 5


def test_map_document_layer_sort_order() -> None:
    doc = MapDocument.new_empty()
    doc.layers["10"] = LayerMetaModel(name="Top")
    doc.layers["2"] = LayerMetaModel(name="Mid")
    doc.layers["fx"] = LayerMetaModel(name="FX")
    assert doc.sorted_layer_ids() == ["1", "2", "10", "fx"]


def test_flood_fill_and_rect_cells() -> None:
    doc = MapDocument.new_empty()
    doc.settings.chunk_size = 4
    # Build a wall on column 2
    for gy in range(4):
        doc.set_tile("1", 2, gy, 9)
    filled = flood_fill_cells(doc, "1", 0, 0, 1)
    assert len(filled) == 8  # columns 0 and 1 across rows 0..3
    assert all(gx < 2 for gx, _gy in filled)

    rc = rect_cells(3, 2, 1, 0)
    assert len(rc) == 9
