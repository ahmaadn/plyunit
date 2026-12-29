from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

from ._types import (
    AABB,
    BodyType,
    BoxShape,
    CircleShape,
    CollisionFilter,
    CollisionInfo,
    CombineRule,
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
from .exceptions import PhysicsError, PhysicsValidationError

if TYPE_CHECKING:
    from plyunit.services.physics.components import (
        JointKind,
        PhysicsArea,
        PhysicsBody,
        PhysicsDebugDraw,
        PhysicsJoint,
    )
    from plyunit.services.physics.nodes import (
        RayCast2D,
        ShapeCast2D,
    )
    from plyunit.services.physics.service import Physics

__all__ = (
    "AABB",
    "BodyType",
    "BoxShape",
    "CircleShape",
    "CollisionFilter",
    "CollisionInfo",
    "CombineRule",
    "JointHandle",
    "JointKind",
    "KinematicCollision",
    "Physics",
    "PhysicsArea",
    "PhysicsBody",
    "PhysicsBodyCreateInfo",
    "PhysicsDebugDraw",
    "PhysicsError",
    "PhysicsHandle",
    "PhysicsJoint",
    "PhysicsShape",
    "PhysicsStepProfile",
    "PhysicsValidationError",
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
        "Physics": "plyunit.services.physics.service",
        "PhysicsArea": "plyunit.services.physics.components.physics_area",
        "PhysicsBody": "plyunit.services.physics.components.physics_body",
        "PhysicsDebugDraw": "plyunit.services.physics.components.debug_draw",
        "JointKind": "plyunit.services.physics.components.physics_joint",
        "PhysicsJoint": "plyunit.services.physics.components.physics_joint",
        "RayCast2D": "plyunit.services.physics.nodes.raycast2d",
        "ShapeCast2D": "plyunit.services.physics.nodes.shapecast2d",
    },
    global_dict=globals(),
    all_exports=__all__,
)
