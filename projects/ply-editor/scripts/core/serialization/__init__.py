"""Serialization helpers for editor documents and scene data."""

from scripts.core.serialization.json_io import (
    known_keys_stripped,
    read_json_safe,
    write_json_atomic,
)
from scripts.core.serialization.scene_codec import decode_scene, encode_scene
from scripts.core.serialization.versioning import CURRENT_VERSION, migrate_to_current

__all__ = (
    "CURRENT_VERSION",
    "decode_scene",
    "encode_scene",
    "known_keys_stripped",
    "migrate_to_current",
    "read_json_safe",
    "write_json_atomic",
)
