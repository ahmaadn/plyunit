from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

from ._types import (
    AABB,
    BodyType,
    BoxShape,
    CircleShape,
    CollisionFilter,
    CollisionInfo,
    JointHandle,
    KinematicCollision,
    PhysicsBodyCreateInfo,
    PhysicsHandle,
    PhysicsShape,
    PhysicsStepProfile,
    PolygonShape,
    SegmentShape,
    ShapeCastHit,
    StaticBody,
)

if TYPE_CHECKING:
    from plyunit.backends.ports.physics import (
        AreaStateView,
        BodyStateView,
        IPhysics,
    )
    from plyunit.services.physics.components import (
        PhysicsArea,
        PhysicsBody,
        PhysicsDebugDraw,
    )
    from plyunit.services.physics.nodes import (
        RayCast2D,
        ShapeCast2D,
    )
    from plyunit.services.physics.service import Physics

__all__ = (
    "AABB",
    "AreaStateView",
    "BodyStateView",
    "BodyType",
    "BoxShape",
    "CircleShape",
    "CollisionFilter",
    "CollisionInfo",
    "IPhysics",
    "JointHandle",
    "KinematicCollision",
    "Physics",
    "PhysicsArea",
    "PhysicsBody",
    "PhysicsBodyCreateInfo",
    "PhysicsDebugDraw",
    "PhysicsHandle",
    "PhysicsShape",
    "PhysicsStepProfile",
    "PolygonShape",
    "RayCast2D",
    "SegmentShape",
    "ShapeCast2D",
    "ShapeCastHit",
    "StaticBody",
)


__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "AreaStateView": "plyunit.backends.ports.physics",
        "BodyStateView": "plyunit.backends.ports.physics",
        "IPhysics": "plyunit.backends.ports.physics",
        "Physics": "plyunit.services.physics.service",
        "PhysicsArea": "plyunit.services.physics.components.physics_area",
        "PhysicsBody": "plyunit.services.physics.components.physics_body",
        "PhysicsDebugDraw": "plyunit.services.physics.components.debug_draw",
        "RayCast2D": "plyunit.services.physics.nodes.raycast2d",
        "ShapeCast2D": "plyunit.services.physics.nodes.shapecast2d",
    },
    global_dict=globals(),
    all_exports=__all__,
)
