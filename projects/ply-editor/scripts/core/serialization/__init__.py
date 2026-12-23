"""Serialization helpers for editor JSON configuration and documents."""

from scripts.core.serialization.json_io import (
    known_keys_stripped,
    read_json_safe,
    write_json_atomic,
)

__all__ = (
    "known_keys_stripped",
    "read_json_safe",
    "write_json_atomic",
)
