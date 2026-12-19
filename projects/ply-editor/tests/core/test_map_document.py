from __future__ import annotations

import sys
from pathlib import Path

import pytest

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.errors import UnsupportedFileVersionError  # noqa: E402
from scripts.core.models.document import DocumentKind  # noqa: E402
from scripts.core.models.map_document import MapDocument  # noqa: E402
from scripts.core.models.scene_components import Sprite, Transform2D, encode_component  # noqa: E402
from scripts.core.serialization.scene_codec import (  # noqa: E402
    decode_node_subtree,
    encode_node_subtree,
)
from scripts.core.serialization.versioning import CURRENT_VERSION  # noqa: E402


def test_map_document_save_and_load_roundtrip(tmp_path: Path) -> None:
    target = tmp_path / "level1.json"
    doc = MapDocument.new_empty(target)
    assert doc.kind is DocumentKind.MAP
    assert doc.title == "level1.json"

    doc.nodes_snapshot = [
        {
            "uid": 1,
            "name": "Player",
            "kind": "sprite",
            "parent_uid": None,
            "index": 0,
            "components": [
                encode_component(Transform2D(x=10.0, y=20.0)),
                encode_component(Sprite(asset_id="hero", width=32.0, height=32.0)),
            ],
        }
    ]
    doc.mark_dirty()
    saved = doc.save()
    assert saved == target.resolve()
    assert not doc.dirty

    loaded = MapDocument.load_from_file(target)
    assert loaded.kind is DocumentKind.MAP
    assert len(loaded.nodes_snapshot) == 1
    assert loaded.nodes_snapshot[0]["name"] == "Player"
    assert loaded.nodes_snapshot[0]["components"][0]["x"] == 10.0


def test_map_document_errors_on_missing_path_or_future_version(tmp_path: Path) -> None:
    untitled = MapDocument.new_empty(None)
    with pytest.raises(ValueError):
        untitled.save()

    bad = tmp_path / "future.json"
    bad.write_text('{"version": 999, "nodes": []}', encoding="utf-8")
    with pytest.raises(UnsupportedFileVersionError):
        MapDocument.load_from_file(bad)


def test_subtree_codec_roundtrip() -> None:
    payload = encode_node_subtree([
        {"uid": 1, "name": "Root", "kind": "node", "parent_uid": None, "components": []}
    ])
    assert payload["version"] == CURRENT_VERSION
    assert payload["format"] == "ply_editor_subtree"
    assert decode_node_subtree(payload)[0]["name"] == "Root"
