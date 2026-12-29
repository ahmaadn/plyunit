"""Catalog of interactive plyunit SceneUnit physics examples."""

from __future__ import annotations

from dataclasses import dataclass

CATEGORIES: tuple[str, ...] = (
    "sandbox",
    "collision",
    "queries",
    "joints",
    "kinematics",
    "lifecycle",
    "stress",
)


@dataclass(frozen=True, slots=True)
class ExampleMeta:
    """Metadata describing one interactive physics example scene."""

    number: int
    slug: str
    category: str
    title: str
    target: str
    summary: str


EXAMPLES: tuple[ExampleMeta, ...] = (
    ExampleMeta(
        number=1,
        slug="sandbox",
        category="sandbox",
        title="Physics Sandbox",
        target="examples.physics.sandbox:SandboxScene",
        summary="Boxes, circles, ramp, moving platform, and PhysicsArea trigger zone.",
    ),
    ExampleMeta(
        number=2,
        slug="shapes-gallery",
        category="collision",
        title="Shapes Gallery",
        target="examples.physics.collision.shapes_gallery:ShapesGalleryScene",
        summary=(
            "Circle, Box, rounded Box, Segment, convex Polygon, and compound bodies."
        ),
    ),
    ExampleMeta(
        number=3,
        slug="restitution-friction",
        category="collision",
        title="Restitution & Friction",
        target="examples.physics.collision.restitution_friction:RestitutionFrictionScene",
        summary="Average vs Multiply bounce lanes and surface friction sliding lanes.",
    ),
    ExampleMeta(
        number=4,
        slug="combine-rules",
        category="collision",
        title="Combine Rules & One-Way",
        target="examples.physics.collision.combine_rules:CombineRulesScene",
        summary=(
            "All 6 CombineRule restitution modes plus rotated/kinematic one-way "
            "platforms."
        ),
    ),
    ExampleMeta(
        number=5,
        slug="stacking-pyramids",
        category="collision",
        title="Stacking Towers & Pyramids",
        target="examples.physics.collision.stacking_pyramids:StackingPyramidsScene",
        summary=(
            "Tall tower and pyramid stability with live solver iterations and "
            "wrecking ball."
        ),
    ),
    ExampleMeta(
        number=6,
        slug="filter-matrix",
        category="collision",
        title="Collision Filter Matrix",
        target="examples.physics.collision.filter_matrix:FilterMatrixScene",
        summary=(
            "OR layer/mask semantics, disjoint filters, bit 31, and group exclusion."
        ),
    ),
    ExampleMeta(
        number=7,
        slug="one-way-platforms",
        category="collision",
        title="One-Way Platforms",
        target="examples.physics.collision.one_way_platforms:OneWayPlatformsScene",
        summary=(
            "Upward pass-through, landing from above, volley launcher, and ray exclude."
        ),
    ),
    ExampleMeta(
        number=8,
        slug="tunneling-ccd",
        category="collision",
        title="High-Speed Tunneling",
        target="examples.physics.collision.tunneling_ccd:TunnelingScene",
        summary="Projectile speed sweep against adjustable thin static walls.",
    ),
    ExampleMeta(
        number=9,
        slug="point-aabb",
        category="queries",
        title="Point, Area & Fast AABB",
        target="examples.physics.queries.point_and_aabb:PointAabbScene",
        summary=(
            "Interactive point_query, exact area_query, and query_aabb_fast probes."
        ),
    ),
    ExampleMeta(
        number=10,
        slug="raycast-sweep",
        category="queries",
        title="Ray Cast Sweep",
        target="examples.physics.queries.raycast_sweep:RaycastSweepScene",
        summary=(
            "Sweeping ray fan comparing ray_cast center vs ray_cast_detailed witness."
        ),
    ),
    ExampleMeta(
        number=11,
        slug="shapecast-vs-collider",
        category="queries",
        title="Shape Cast vs Collider",
        target="examples.physics.queries.shapecast_vs_collider:ShapeCastScene",
        summary=(
            "Circle, Box, and rounded Box shape_cast against real collider AABB bounds."
        ),
    ),
    ExampleMeta(
        number=12,
        slug="sensor-raynodes",
        category="queries",
        title="Sensors, RayCast2D & ShapeCast2D",
        target="examples.physics.queries.sensor_raynodes:SensorRayNodesScene",
        summary=(
            "Live PhysicsArea monitoring/monitorable, body sensor, and moving "
            "ray nodes."
        ),
    ),
    ExampleMeta(
        number=13,
        slug="pin-pendulums",
        category="joints",
        title="Pin Joint Pendulums",
        target="examples.physics.joints.pin_pendulums:PinPendulumsScene",
        summary="1-link, 2-link, and adjustable N-link pin joint pendulums.",
    ),
    ExampleMeta(
        number=14,
        slug="distance-spring",
        category="joints",
        title="Distance / Spring Joints",
        target="examples.physics.joints.distance_spring:DistanceSpringScene",
        summary="Stiffness comparison lanes and live stiffness/damping controls.",
    ),
    ExampleMeta(
        number=15,
        slug="chains-bridges-ragdoll",
        category="joints",
        title="Chains, Bridges & Ragdolls",
        target="examples.physics.joints.chains_bridges_ragdoll:ChainsBridgesScene",
        summary=(
            "Suspension bridge with jointed ragdolls and interactive boulder drops."
        ),
    ),
    ExampleMeta(
        number=16,
        slug="moving-platforms",
        category="kinematics",
        title="Moving Platforms",
        target="examples.physics.kinematics.moving_platforms:MovingPlatformsScene",
        summary="Smooth kinematic carry alongside a periodic teleport velocity spike.",
    ),
    ExampleMeta(
        number=17,
        slug="move-and-collide",
        category="kinematics",
        title="move_and_collide Lab",
        target="examples.physics.kinematics.move_and_collide:MoveAndCollideScene",
        summary=(
            "Kinematic actor under a rotatable/scalable parent with sensor "
            "pass-through."
        ),
    ),
    ExampleMeta(
        number=18,
        slug="move-and-slide",
        category="kinematics",
        title="move_and_slide Slopes",
        target="examples.physics.kinematics.move_and_slide:MoveAndSlideScene",
        summary="Patrolling or controllable actor across slopes and V-crevice corners.",
    ),
    ExampleMeta(
        number=19,
        slug="teleport-interp",
        category="kinematics",
        title="Teleport & Child Sync",
        target="examples.physics.kinematics.teleport_interp:TeleportInterpScene",
        summary=(
            "Dynamic parent with child follower, spin wraparound, and teleport probe."
        ),
    ),
    ExampleMeta(
        number=20,
        slug="detach-reattach",
        category="lifecycle",
        title="Detach / Reattach",
        target="examples.physics.lifecycle.detach_reattach:DetachReattachScene",
        summary="Pause and resume a jointed PhysicsBody across detach/reattach cycles.",
    ),
    ExampleMeta(
        number=21,
        slug="shape-hotswap",
        category="lifecycle",
        title="Shape Hot-Swap",
        target="examples.physics.lifecycle.shape_hotswap:ShapeHotswapScene",
        summary=(
            "Live shape replacement on an active PhysicsBody with atomic invalid test."
        ),
    ),
    ExampleMeta(
        number=22,
        slug="body-storm",
        category="stress",
        title="Body Storm",
        target="examples.physics.stress.body_storm:BodyStormScene",
        summary=(
            "Spawn bursts in bulk Physics.create_body or NodeUnit PhysicsBody mode."
        ),
    ),
    ExampleMeta(
        number=23,
        slug="mass-ratio",
        category="stress",
        title="Mass Ratios",
        target="examples.physics.stress.mass_ratio:MassRatioScene",
        summary=(
            "Heavy-on-light stacks from 1:10 to 1:100000 with adjustable iterations."
        ),
    ),
    ExampleMeta(
        number=24,
        slug="card-house",
        category="collision",
        title="Card House",
        target="examples.physics.collision.card_house:CardHouseScene",
        summary=(
            "Multi-level triangular house of cards testing thin-body friction and "
            "solver stability."
        ),
    ),
    ExampleMeta(
        number=25,
        slug="buoyancy",
        category="sandbox",
        title="Buoyancy",
        target="examples.physics.buoyancy:BuoyancyScene",
        summary=(
            "Floating and sinking shapes driven by Archimedes buoyancy inside a "
            "PhysicsArea water tank."
        ),
    ),
)


def _normalize(value: str) -> str:
    return value.strip().lower().replace("_", "-")


def by_slug(query: str) -> ExampleMeta:
    """Resolve an example by slug, category-slug alias, or 1-based number."""
    norm = _normalize(query)
    for meta in EXAMPLES:
        if norm in (
            meta.slug,
            f"{meta.category}-{meta.slug}",
            str(meta.number),
            f"{meta.number:02d}",
        ):
            return meta
    known = ", ".join(m.slug for m in EXAMPLES)
    raise KeyError(f"Unknown physics example {query!r}. Known: {known}")


def by_category(category: str | None) -> list[ExampleMeta]:
    """Return examples matching ``category`` (or all when ``None`` / ``'all'``)."""
    if category is None or category.strip().lower() == "all":
        return list(EXAMPLES)
    cat = _normalize(category)
    return [m for m in EXAMPLES if m.category == cat]
