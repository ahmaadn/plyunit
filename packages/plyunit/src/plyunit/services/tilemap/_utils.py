"""Service-local helpers for tilemap encoding and tile geometry."""

from __future__ import annotations

import base64
import struct
import zlib
from collections.abc import Callable

from .exceptions import TileEncodingError

type RawLayerData = str | list[int]
"""Raw representation of a single tile layer: an encoded string or a list of ints."""
type DecoderFn = Callable[[RawLayerData], list[int]]
"""Decoder function type: takes :data:`RawLayerData` and returns a list of ints."""
type EncoderFn = Callable[[list[int]], RawLayerData]
"""Encoder function type: takes a list of ints and returns :data:`RawLayerData`."""

__all__ = (
    "DECODER_REGISTRY",
    "ENCODER_REGISTRY",
    "DecoderFn",
    "EncoderFn",
    "RawLayerData",
    "decode_array",
    "decode_base64_zlib",
    "decode_csv",
    "encode_array",
    "encode_base64_zlib",
    "encode_csv",
    "get_decoder",
    "get_encoder",
    "register_decoder",
    "register_encoder",
    "source_size",
    "tile_dest_rect",
    "tile_is_oversized",
    "tile_overhang",
)


def decode_array(data: RawLayerData) -> list[int]:
    """Array decoder — passthrough when data is already a list of ints."""
    if isinstance(data, list):
        return data
    return [int(x) for x in str(data).split(",") if x.strip()]


def decode_csv(data: RawLayerData) -> list[int]:
    """Decode a CSV string (comma-separated) into a list of integers."""
    if isinstance(data, list):
        return data
    return [int(x) for x in str(data).split(",") if x.strip()]


def decode_base64_zlib(data: RawLayerData) -> list[int]:
    """Decode base64+zlib (little-endian uint32) into a list of integers."""
    if isinstance(data, list):
        return data
    compressed = base64.b64decode(str(data))
    binary_data = zlib.decompress(compressed)
    count = len(binary_data) // 4
    return list(struct.unpack(f"<{count}I", binary_data))


def encode_array(data: list[int]) -> list[int]:
    """Array encoder — passthrough, returns the list of integers unchanged."""
    return data


def encode_csv(data: list[int]) -> str:
    """Encode a list of integers into a CSV string (comma-separated)."""
    return ",".join(map(str, data))


def encode_base64_zlib(data: list[int]) -> str:
    """Encode a list of integers into base64 of zlib (little-endian uint32)."""
    binary_data = struct.pack(f"<{len(data)}I", *data)
    compressed = zlib.compress(binary_data)
    return base64.b64encode(compressed).decode("utf-8")


DECODER_REGISTRY: dict[str, DecoderFn] = {
    "array": decode_array,
    "csv": decode_csv,
    "base64_zlib": decode_base64_zlib,
}

ENCODER_REGISTRY: dict[str, EncoderFn] = {
    "array": encode_array,
    "csv": encode_csv,
    "base64_zlib": encode_base64_zlib,
}


def get_decoder(name: str) -> DecoderFn:
    """Get the decoder for a format name."""
    if name not in DECODER_REGISTRY:
        raise TileEncodingError(f"Unknown encoding: '{name}'")
    return DECODER_REGISTRY[name]


def get_encoder(name: str) -> EncoderFn:
    """Get the encoder for a format name."""
    if name not in ENCODER_REGISTRY:
        raise TileEncodingError(f"Unknown encoding: '{name}'")
    return ENCODER_REGISTRY[name]


def register_decoder(name: str, fn: DecoderFn) -> None:
    """Register a custom decoder in the global registry."""
    DECODER_REGISTRY[name] = fn


def register_encoder(name: str, fn: EncoderFn) -> None:
    """Register a custom encoder in the global registry."""
    ENCODER_REGISTRY[name] = fn


def _normalize_tile_size(tile_size: int | tuple[int, int]) -> tuple[float, float]:
    """Normalize a square int or ``(w, h)`` tuple into positive float extents."""
    if isinstance(tile_size, tuple):
        return (float(max(1, tile_size[0])), float(max(1, tile_size[1])))
    ts = float(max(1, tile_size))
    return (ts, ts)


def source_size(
    tile_size: int | tuple[int, int],
    source_w: float,
    source_h: float,
) -> tuple[float, float]:
    """Effective image size, with a fallback to the cell size."""
    tw, th = _normalize_tile_size(tile_size)
    w = abs(float(source_w))
    h = abs(float(source_h))
    return (w if w > 0.0 else tw, h if h > 0.0 else th)


def tile_dest_rect(
    col: float,
    row: float,
    tile_size: int | tuple[int, int],
    source_w: float,
    source_h: float,
) -> tuple[float, float, float, float]:
    """Destination rect for a tile: native size, anchored at bottom-left."""
    tw, th = _normalize_tile_size(tile_size)
    w, h = source_size(tile_size, source_w, source_h)
    x = float(col) * tw
    bottom = (float(row) + 1.0) * th
    return (x, bottom - h, w, h)


def tile_is_oversized(
    tile_size: int | tuple[int, int], source_w: float, source_h: float
) -> bool:
    """True when the image exceeds one grid cell."""
    w, h = source_size(tile_size, source_w, source_h)
    tw, th = _normalize_tile_size(tile_size)
    return w > tw or h > th


def tile_overhang(
    tile_size: int | tuple[int, int], source_w: float, source_h: float
) -> tuple[float, float]:
    """Image overhang beyond the cell, as ``(right, up)``."""
    w, h = source_size(tile_size, source_w, source_h)
    tw, th = _normalize_tile_size(tile_size)
    return (max(0.0, w - tw), max(0.0, h - th))
