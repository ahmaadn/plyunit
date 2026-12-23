"""Tilemap I/O, encoding/decoding, schema validation, and physics-baking adapter.

This service isolates all ``plyunit.services.tilemap`` imports so
``scripts/core/`` remains pure Python.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import plyunit
from plyunit.services.tilemap import (
    DECODER_REGISTRY,
    ENCODER_REGISTRY,
    bake_all_chunks,
    parse_map_config,
    source_size,
    tile_dest_rect,
    tile_is_oversized,
    tile_overhang,
)
from scripts.core import limits
from scripts.core.errors import MapSchemaError
from scripts.core.models.map_document import (
    ChunkModel,
    LayerMetaModel,
    MapDocument,
    MapObjectModel,
    MapSettingsModel,
    TilePhysicsModel,
    TilesetEntryModel,
)
from scripts.core.serialization.json_io import write_json_atomic

__all__ = (
    "MapIOService",
    "bake_and_write_map",
    "build_raw_map_dict",
    "load_map_document",
    "source_size",
    "tile_dest_rect",
    "tile_is_oversized",
    "tile_overhang",
)

_REQUIRED_SETTINGS_KEYS = ("tile_size", "chunk_size", "encoding", "background_color")


def load_map_document(path: Path) -> MapDocument:
    """Load, validate, and decode a tilemap JSON file into a ``MapDocument``."""
    resolved = path.resolve()
    try:
        raw_text = resolved.read_text(encoding="utf-8")
        raw: Any = json.loads(raw_text)
    except (OSError, json.JSONDecodeError) as exc:
        raise MapSchemaError(f"Failed to read map JSON '{resolved}': {exc}") from exc

    if not isinstance(raw, dict):
        raise MapSchemaError(f"Map JSON root must be an object: {resolved}")

    settings_raw = raw.get("settings")
    if not isinstance(settings_raw, dict):
        raise MapSchemaError(f"Map JSON missing required 'settings' object: {resolved}")
    for req_key in _REQUIRED_SETTINGS_KEYS:
        if req_key not in settings_raw:
            raise MapSchemaError(
                f"Map JSON missing required 'settings.{req_key}': {resolved}"
            )

    try:
        cfg = parse_map_config(raw)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise MapSchemaError(f"Invalid map schema in '{resolved}': {exc}") from exc

    tile_w = max(1, int(cfg.settings.tile_size[0]))
    tile_h = max(1, int(cfg.settings.tile_size[1]))
    chunk_size = max(1, int(cfg.settings.chunk_size))
    default_encoding = str(cfg.settings.encoding)
    if default_encoding not in DECODER_REGISTRY:
        raise MapSchemaError(
            f"Unsupported map encoding {default_encoding!r} in '{resolved}'"
        )

    settings = MapSettingsModel(
        tile_size=(tile_w, tile_h),
        chunk_size=chunk_size,
        encoding=default_encoding,
        background_color=(
            int(cfg.settings.background_color[0]),
            int(cfg.settings.background_color[1]),
            int(cfg.settings.background_color[2]),
            int(cfg.settings.background_color[3]),
        ),
    )

    tilesets: dict[int, TilesetEntryModel] = {}
    for gid, entry in cfg.tilesets.items():
        asset_id = str(entry.asset_id) if entry.asset_id is not None else ""
        physics_model: TilePhysicsModel | None = None
        if isinstance(entry.physics, dict) and entry.physics:
            physics_model = TilePhysicsModel.from_dict(
                dict(entry.physics), tile_w, tile_h
            )
        tilesets[int(gid)] = TilesetEntryModel(
            gid=int(gid),
            asset_id=asset_id,
            physics=physics_model,
        )

    layers: dict[str, LayerMetaModel] = {}
    for layer_id, meta in cfg.layers.items():
        layers[str(layer_id)] = LayerMetaModel.from_dict(
            str(layer_id), dict(meta) if isinstance(meta, dict) else {}
        )

    objects = [
        MapObjectModel.from_dict(dict(obj))
        for obj in cfg.objects
        if isinstance(obj, dict)
    ]

    expected_len = chunk_size * chunk_size
    chunks: dict[str, ChunkModel] = {}
    for key, cd in cfg.chunks.items():
        enc = cd.encoding or default_encoding
        decoder = DECODER_REGISTRY.get(enc)
        if decoder is None:
            raise MapSchemaError(
                f"Unsupported chunk encoding {enc!r} in chunk {key!r} of '{resolved}'"
            )
        decoded_layers: dict[str, list[int]] = {}
        for layer_id, raw_layer in cd.raw_layers.items():
            try:
                gids = list(decoder(raw_layer))
            except Exception as exc:
                raise MapSchemaError(
                    f"Failed to decode chunk {key!r} layer {layer_id!r} "
                    f"with encoding {enc!r}: {exc}"
                ) from exc
            if len(gids) < expected_len:
                gids.extend([0] * (expected_len - len(gids)))
            elif len(gids) > expected_len:
                gids = gids[:expected_len]
            decoded_layers[str(layer_id)] = gids

        chunks[str(key)] = ChunkModel(
            chunk_x=int(cd.chunk_x),
            chunk_y=int(cd.chunk_y),
            encoding=cd.encoding if isinstance(cd.encoding, str) else None,
            layers=decoded_layers,
            baked_physics={
                str(lid): dict(bdata)
                for lid, bdata in copy.deepcopy(cd.baked_physics).items()
            },
        )

    doc = MapDocument(
        kind=doc_kind(),
        file_path=resolved,
        version=str(cfg.version),
        map_type=str(cfg.map_type),
        settings=settings,
        tilesets=tilesets,
        layers=layers,
        objects=objects,
        chunks=chunks,
        active_layer_id=limits.LAYER_BASE,
        inspector_context="settings",
    )
    doc.ensure_active_layer()
    if not doc.layers:
        doc.active_layer_id = limits.LAYER_BASE
    return doc


def doc_kind():
    from scripts.core.models.document import DocumentKind

    return DocumentKind.MAP


def build_raw_map_dict(
    doc: MapDocument,
    *,
    clear_empty_chunks: bool = False,
) -> dict[str, Any]:
    """Build a pure-data ``MapConfigData`` snapshot safe for worker threads.

    Guarantees:
    - All 4 ``settings`` fields + ``version`` + ``map_type`` are emitted.
    - Chunk ``"encoding"`` key is omitted when ``chunk.encoding is None``.
    - Tileset ``"physics"`` key is omitted when ``entry.physics is None``.
    - All physics shapes are explicit dicts.
    - When ``clear_empty_chunks`` is True, chunks whose layers contain no
      non-zero GIDs (and all-zero layer arrays) are omitted from the output.
    """
    default_enc = (
        doc.settings.encoding
        if doc.settings.encoding in ENCODER_REGISTRY
        else limits.DEFAULT_ENCODING
    )
    cs = max(1, int(doc.settings.chunk_size))
    expected_len = cs * cs

    tilesets_out: dict[str, dict[str, Any]] = {}
    for gid in sorted(doc.tilesets.keys()):
        entry = doc.tilesets[gid]
        tilesets_out[str(gid)] = entry.to_dict()

    layers_out: dict[str, dict[str, Any]] = {}
    for layer_id in doc.sorted_layer_ids():
        layers_out[layer_id] = doc.layers[layer_id].to_dict()

    objects_out = [obj.to_dict() for obj in doc.objects]

    chunks_out: dict[str, dict[str, Any]] = {}
    for key in sorted(doc.chunks.keys()):
        chunk = doc.chunks[key]
        if clear_empty_chunks and chunk.is_empty():
            continue
        enc = (
            chunk.encoding
            if chunk.encoding and chunk.encoding in ENCODER_REGISTRY
            else default_enc
        )
        encoder = ENCODER_REGISTRY[enc]
        encoded_layers: dict[str, str | list[int]] = {}
        for layer_id, gids in chunk.layers.items():
            padded = list(gids[:expected_len])
            if clear_empty_chunks and not any(g != 0 for g in padded):
                continue
            if len(padded) < expected_len:
                padded.extend([0] * (expected_len - len(padded)))
            encoded_layers[layer_id] = encoder(padded)
        if clear_empty_chunks and not encoded_layers:
            continue
        chunk_dict: dict[str, Any] = {
            "chunk_x": int(chunk.chunk_x),
            "chunk_y": int(chunk.chunk_y),
            "layers": encoded_layers,
        }
        if chunk.encoding is not None:
            chunk_dict["encoding"] = chunk.encoding
        chunks_out[key] = chunk_dict

    return {
        "version": doc.version or limits.MAP_VERSION,
        "map_type": doc.map_type or limits.DEFAULT_MAP_TYPE,
        "settings": {
            "tile_size": [
                max(1, int(doc.settings.tile_size[0])),
                max(1, int(doc.settings.tile_size[1])),
            ],
            "chunk_size": cs,
            "encoding": default_enc,
            "background_color": [
                int(doc.settings.background_color[0]),
                int(doc.settings.background_color[1]),
                int(doc.settings.background_color[2]),
                int(doc.settings.background_color[3]),
            ],
        },
        "tilesets": tilesets_out,
        "layers": layers_out,
        "objects": objects_out,
        "chunks": chunks_out,
    }


def bake_and_write_map(
    raw_dict: dict[str, Any], path: Path
) -> dict[str, dict[str, dict[str, Any]]]:
    """Worker-thread-safe physics bake + atomic JSON write.

    Attaches non-empty ``baked_physics`` dicts to chunks and removes stale
    ``baked_physics`` from chunks without any collision bodies.
    """
    payload = copy.deepcopy(raw_dict)
    baked_all = bake_all_chunks(payload, dict(DECODER_REGISTRY))

    chunks = payload.get("chunks", {})
    for key, chunk_dict in chunks.items():
        baked = baked_all.get(key)
        if baked:
            chunk_dict["baked_physics"] = copy.deepcopy(baked)
        else:
            chunk_dict.pop("baked_physics", None)

    resolved = path.resolve()
    if not write_json_atomic(resolved, payload):
        raise OSError(f"Failed to write map file: {resolved}")
    return {
        str(k): {str(lid): dict(bdata) for lid, bdata in copy.deepcopy(v).items()}
        for k, v in baked_all.items()
    }


class MapIOService(plyunit.ServiceUnit):
    """Service adapter wrapping tilemap load, snapshot build, bake, and save."""

    def __init__(self) -> None:
        super().__init__("MapIOService", tags={"service", "map_io"})

    def load(self, path: Path) -> MapDocument:
        return load_map_document(path)

    def build_snapshot(
        self, doc: MapDocument, *, clear_empty_chunks: bool = False
    ) -> dict[str, Any]:
        return build_raw_map_dict(doc, clear_empty_chunks=clear_empty_chunks)

    def bake_and_save(
        self, raw_dict: dict[str, Any], path: Path
    ) -> dict[str, dict[str, dict[str, Any]]]:
        return bake_and_write_map(raw_dict, path)
