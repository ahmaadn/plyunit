# Research: Alternative 2D Physics Backend with Rust + Rapier (`rapier2d`) for `plyunit`

Date: 2026-12-25

## Summary

Adding a Rust-backed 2D physics backend using **`rapier2d` v0.36.1** as an optional Cargo feature (`rapier`, `default = []`) inside the existing unified **`plyunit-native`** crate (`PyO3 0.30.1`, `abi3-py313`) gives `plyunit` a high-performance, zero-extra-Python-dependency physics engine while keeping `pymunk` selectable. Lifting `PhysicsBody`, `PhysicsArea`, and `PhysicsDebugDraw` into shared backend-agnostic components and splitting configuration into explicit `RapierConfig` and `PymunkConfig` eliminates cross-backend boilerplate and removes ambiguous Pymunk-only fields from Rapier setups.

## Primary Sources & Findings

### 1. `rapier2d` v0.36.1 Crate & Features

- **Latest version** (verified via `cargo info rapier2d` on 2026-12-25): `rapier2d = "0.36.1"`, `parry2d = "0.31.1"`, `glamx = "0.3.1"`, MSRV Rust `1.86`.
- **Default features**: `[dim2, f32, std, block-solver]` (includes 4-wide stable SIMD via `wide`).
- **Optimization features enabled**:
  - `parallel`: multithreaded broad-phase, narrow-phase, and constraint solver via `rayon`.
  - `simd8`: widens 32-bit float SIMD lanes in `parry2d` / solver from 4 to 8.
- **Optional Cargo feature in `packages/plyunit-native/Cargo.toml`**:
  - `default = []`, `rapier = ["dep:rapier2d"]`.
  - `./scripts/build_native_wsl.sh` builds core `plyunit._native` without Rapier.
  - `./scripts/build_native_wsl.sh --rapier` builds `plyunit._native` with `plyunit._native.physics`.

### 2. Rapier v0.36 Pipeline, BVH Broad-Phase & Ephemeral `QueryPipeline`

Source: `rapier2d-0.36.1/src/pipeline/physics_pipeline/mod.rs`, `src/pipeline/query_pipeline.rs`.

- `PhysicsPipeline::step(...)` takes `SoftBodySet` alongside `RigidBodySet`, `ColliderSet`, `BroadPhaseBvh`, `NarrowPhase`, `IslandManager`, `ImpulseJointSet`, `MultibodyJointSet`, and `CCDSolver`.
- `BroadPhaseBvh::as_query_pipeline(...)` produces an ephemeral `QueryPipeline` directly reusing the BVH acceleration tree (no separate Python `QuadTree` needed).
- `QueryPipeline::intersect_ray`, `intersect_point`, `intersect_aabb_conservative`, and `parry::query::QueryDispatcher::cast_shapes` power `ray_cast`, `point_query`, `area_query`, `query_aabb_fast`, and `shape_cast`.

### 3. Pixel-Space Coordinates (`IntegrationParameters::length_unit`)

Source: `docs.rs/rapier2d/latest` (`IntegrationParameters`), `rapier.rs`.

- `plyunit` uses pixel coordinates (e.g., gravity `(0, 900)`, boxes `32x32`).
- Setting `IntegrationParameters::length_unit` (explicit on `RapierConfig`, e.g., `100.0` pixels/meter) scales Rapier's internal tolerances and sleep thresholds automatically without manual pixel-to-meter conversion on every API call.

### 4. Exact `CollisionFilter` Parity & Thread-Safe GIL Release

- Each collider packs `(handle: u32, layer: u32, mask: u32, group: u16, flags: u16)` into Rapier's `Collider::user_data: u128` — zero `HashMap` lookups inside `PhysicsHooks` or `EventHandler`.
- `PlyunitHooks` implements `filter_contact_pair` and `filter_intersection_pair` with exact Godot/Pymunk OR-semantics (`(A.layer & B.mask) != 0 || (B.layer & A.mask) != 0`, rejecting same non-zero `group`), plus `modify_solver_contacts` (`ModifiableContacts::Rigid`) for Y-down one-way platforms.
- `PlyunitEventCollector` records collision/sensor events in a `Mutex<Vec<RawEvent>>` with zero Python calls during `step()`, enabling `py.detach(...)` to release the GIL while Rayon runs.

### 5. Direct Rust-to-Rust `NativeTransformStore` Sync

- `NativeTransformStore` (`packages/plyunit-native/src/transform.rs`) exposes `pub(crate)` `read_world_pose` and `apply_physics_world_pose` helpers.
- `NativePhysicsWorld::sync_kinematics_from_store` and `sync_dynamics_to_store` read/write store slots in a single FFI call per `step(dt)`, returning moved slot indices as `NativeBuffer("i32", (k,))` for `SpatialIndex`.
