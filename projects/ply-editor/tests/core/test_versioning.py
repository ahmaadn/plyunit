from __future__ import annotations

import sys
from pathlib import Path

import pytest

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.errors import UnsupportedFileVersionError  # noqa: E402
from scripts.core.serialization import versioning  # noqa: E402
from scripts.core.serialization.scene_codec import decode_scene, encode_scene  # noqa: E402


def test_scene_codec_roundtrip() -> None:
    payload = encode_scene([{"uid": 1, "kind": "Sprite"}])
    assert payload["version"] == versioning.CURRENT_VERSION
    assert decode_scene(payload) == [{"uid": 1, "kind": "Sprite"}]


def test_version_migration_and_future_version_rejection() -> None:
    def _v1_to_v2(data: dict) -> dict:
        data = dict(data)
        data["migrated"] = True
        return data

    versioning.register_migration(1, _v1_to_v2)
    try:
        upgraded = versioning.migrate_to_current({"version": 1}, current_version=2)
        assert upgraded["version"] == 2
        assert upgraded["migrated"] is True
    finally:
        versioning._MIGRATIONS.pop(1, None)

    with pytest.raises(UnsupportedFileVersionError):
        versioning.migrate_to_current({"version": 99}, current_version=1)
