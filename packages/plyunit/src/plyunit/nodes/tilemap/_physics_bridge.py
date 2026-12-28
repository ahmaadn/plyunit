"""Convert baked tilemap collision data through the configured physics service.

Box offsets describe top-left corners in baked data, so conversion shifts them
by half the box size to match the portable engine shape's center convention.
Native collision callbacks belong to the selected physics backend.
"""

from __future__ import annotations

import logging
import math
from typing import Any

from plyunit.services.physics._types import (
    BoxShape,
    CircleShape,
    CollisionFilter,
    PhysicsShape,
    PolygonShape,
    StaticBody,
)

from ._types import BakedStaticBody, PhysicsShape as BakedShape

logger = logging.getLogger(__name__)


class TileMapPhysicsBridge:
    """Bridge from baked tilemap data to Physics (backend-agnostic).

    Chunk-oriented lifecycle for compatibility with both eager spawn
    (on_ready) and streaming (ChunkTile load/unload per chunk).

    ``physics`` must expose:
    - ``add_static_batch`` / ``remove_static`` / ``install_one_way_handler``
    """

    def __init__(
        self,
        physics: Any,
        tile_size: int,
        chunk_size: int,
    ) -> None:
        """Initializes the bridge with the Physics instance and tilemap dimensions.

        Args:
            physics: Backend-agnostic Physics used to add/remove static
                bodies and install handlers.
            tile_size: Size of one tile edge in pixels.
            chunk_size: Number of tiles per chunk side (square).
        """
        self._physics = physics
        self._tile_size = tile_size
        self._chunk_size = chunk_size
        self._one_way_installed = False

    def spawn_bodies(self, bodies: list[BakedStaticBody]) -> list[int]:
        """Converts and registers a batch of static bodies with Physics.

        Validates every body before calling ``add_static_batch`` so errors are
        atomic (zero bodies spawned on failure).
        """
        if not bodies:
            return []
        statics = [self._to_static(b) for b in bodies]
        self._physics.add_static_batch(statics)
        return [s.id for s in statics]

    def despawn_bodies(self, ids: list[int]) -> None:
        """Removes a batch of static bodies by id.

        Args:
            ids: IDs of the static bodies to remove.
        """
        for sid in ids:
            self._physics.remove_static(sid)

    def install_one_way_handler(self) -> None:
        """Installs the pre-solve handler for one-way platforms (idempotent).

        Repeated calls never add the handler more than once.
        """
        if self._one_way_installed:
            return
        self._physics.install_one_way_handler()
        self._one_way_installed = True

    def _to_static(self, body: BakedStaticBody) -> Any:
        """Converts one baked body into a ``StaticBody``."""
        wx, wy = body["world_pos"]
        friction = body.get("friction", 0.0)
        restitution = body.get("restitution", 0.0)
        shape = self._to_shape(body["shape"], friction, restitution)
        is_one_way = bool(body.get("is_one_way", False))
        return StaticBody(
            position=(wx, wy),
            shapes=[shape],
            filter=CollisionFilter(
                layer=body.get("physics_layer", 1),
                mask=body.get("physics_mask", 0xFFFFFFFF),
                group=0,
            ),
            is_one_way=is_one_way,
            user_data={
                "is_one_way": is_one_way,
                "friction": friction,
                "restitution": restitution,
            },
        )

    def _to_shape(
        self,
        shape: BakedShape,
        friction: float,
        elasticity: float,
    ) -> PhysicsShape:
        """Converts one baked shape dict into a :class:`PhysicsShape`."""
        from .exceptions import TileMapShapeError

        kind = shape["kind"]
        if shape["kind"] == "box":
            ox, oy = shape.get("offset", (0.0, 0.0))
            sw, sh = shape.get("size", (0.0, 0.0))
            if not (math.isfinite(sw) and math.isfinite(sh)) or sw <= 0.0 or sh <= 0.0:
                raise TileMapShapeError(
                    "Baked box shape must have finite width/height > 0, "
                    f"got {(sw, sh)!r}"
                )
            # baked offset = box top-left relative to the tile; BoxShape uses
            # the center → shift by half the size.
            return BoxShape(
                width=sw,
                height=sh,
                offset=(ox + sw / 2.0, oy + sh / 2.0),
                friction=friction,
                elasticity=elasticity,
            )
        if shape["kind"] == "circle":
            ox, oy = shape.get("offset", (0.0, 0.0))
            radius = shape.get("radius", 0.0)
            if not math.isfinite(radius) or radius <= 0.0:
                raise TileMapShapeError(
                    f"Baked circle shape must have finite radius > 0, got {radius!r}"
                )
            return CircleShape(
                radius=radius,
                offset=(ox, oy),
                friction=friction,
                elasticity=elasticity,
            )
        if shape["kind"] == "polygon":
            verts = shape.get("vertices", [])
            if len(verts) < 3:
                raise TileMapShapeError(
                    f"Baked polygon shape needs at least 3 vertices, got {len(verts)}"
                )
            return PolygonShape(
                vertices=[(float(v[0]), float(v[1])) for v in verts],
                friction=friction,
                elasticity=elasticity,
            )
        raise TileMapShapeError(f"Unknown baked shape kind: {kind!r}")
