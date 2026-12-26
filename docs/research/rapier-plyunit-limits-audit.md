# Plyunit + Rapier2D Physics Stack — Primary-Source Limits, Bugs & Audit Report

> **Status update (2026-12-26):** Findings and fixes from this baseline audit have been resolved and verified (34 examples: `PASS=23, KNOWN_LIMIT=11, BUG=0, CRASH=0, SKIP=0`; `pytest`: `1252 passed`). See [rapier-plyunit-fixes-verification.md](rapier-plyunit-fixes-verification.md). The original audit text below is preserved for historical reference.

**Audit scope:** Read-only primary-source audit of the Rust `plyunit-native` crate (`rapier2d 0.36.1`), Python `Physics` service, `IPhysics` port, physics components/nodes, `TransformStore` native binding, `TileMap` physics bridge/baker, config/docs, and `benchmarks/physics_benchmark.py`.

**Evidence labels used throughout:**
- **`[CONFIRMED]`** — directly verified in source code (file path + symbol + line range cited).
- **`[HYPOTHESIS]`** — inferred from source code and/or `rapier2d 0.36.1` semantics; requires runtime reproduction to confirm exact behavior.
- **Line-number note:** `read_file` returns unnumbered text split at explicit bounds (e.g. `1-800`, `801-1600`, `1601-1646`). Anchor-adjacent line numbers are exact; mid-block ranges denote the enclosing function/statement block verified directly against file contents.

**Audit limitation (transparent disclosure):** `run_command` timed out waiting for user permission (60s), so directory enumeration/grep of test files and execution of `pytest` / `cargo test` could not be performed. Direct `read_file` probes confirmed `.cargo/config.toml` and `packages/plyunit-native/.cargo/config.toml` do not exist, and verified `packages/plyunit/pyproject.toml` and `packages/plyunit/tests/conftest.py`, but the full list of existing physics test files could not be enumerated (see Section 4).

---

## 1. Exact Verified Inventory of Implemented APIs

### 1.1 Build, Crate & Module Loading
- **`packages/plyunit-native/Cargo.toml` (L1–22):** `plyunit-native` v0.4.0, Rust edition 2024, `cdylib`, `pyo3 = { version = "0.30.1", features = ["extension-module", "abi3-py313"] }`, `default = []`, `rapier = ["dep:rapier2d"]`, `rapier2d = { version = "0.36.1", optional = true, features = ["parallel", "simd8"] }` (L16). Release profile: `opt-level = 3`, `lto = "thin"`, `codegen-units = 1`, `strip = "symbols"`.
- **`packages/plyunit-native/src/lib.rs` (L7–8, L42–43):** Conditionally compiles `mod physics;` and registers `plyunit._native.physics` when `#[cfg(feature = "rapier")]`.
- **`scripts/build_native_wsl.sh` (L1–87):** Cross-compiles to `x86_64-pc-windows-msvc` via `cargo xwin build --release` with `--features rapier` when `--rapier` is passed. **No `RUSTFLAGS` / `target-cpu` flag is set** (L68–73).
- **`packages/plyunit/src/plyunit/native.py` (L109–128):** Exposes `has_physics() -> bool` and fail-fast `load_physics() -> NativePhysicsModule`.
- **`packages/plyunit/src/plyunit/_native.pyi` (L700–938):** Typed stub for `NativePhysicsWorld`, `NativePhysicsModule`, and `NativeModule`.
- **`packages/plyunit/src/plyunit/services/physics/__init__.py` (L1–85):** Lazy-loads `AreaStateView`, `BodyStateView`, `IPhysics`, `Physics`, `PhysicsArea`, `PhysicsBody`, `PhysicsDebugDraw`, `RayCast2D`, `ShapeCast2D`; eagerly re-exports `_types.py` dataclasses/enums.

### 1.2 Rust `NativePhysicsWorld` (`packages/plyunit-native/src/physics.rs`, 1646 lines)
`#[pyclass(unsendable)]`. Version string: `"0.4.0-rapier2d-0.36.1"` (L1639).

| Category | Exposed PyO3 methods | Notes |
| --- | --- | --- |
| Init & config | `new(gravity_x=0, gravity_y=900, length_unit=100, iterations=4, damping=1, sleep_time_threshold=0.5, idle_speed_threshold=10)`, `gravity` getter, `set_gravity`, `set_iterations`, `set_damping`, `set_sleeping(enabled, threshold)`, `set_one_way_enabled` | Sets `params.length_unit = length_unit.max(1e-3)` and `num_solver_iterations = iterations.max(1)`. |
| Bodies & shapes | `add_body(handle, kind, x, y, rotation_deg, mass, fixed_rotation, gravity_scale, linear_damping, angular_damping, shapes)`, `remove_body`, `replace_shapes`, `clear_statics` | `kind`: `0=DYNAMIC`, `1=KINEMATIC`, `2=STATIC`, `3=AREA`. `shapes`: `Vec<ShapeSpec>` (9-tuple). Shape kinds: `0=CIRCLE`, `1=BOX`, `2=SEGMENT`, `3=POLYGON`. |
| TransformStore binding | `bind_transform_slot(handle, store, slot, is_dynamic)`, `unbind_transform_slot(handle)`, `sync_bound_kinematics(store, dt)`, `sync_bound_dynamics(store) -> NativeBuffer` | Also keeps **unused legacy** batch methods `sync_kinematics_from_store` and `sync_dynamics_to_store` (L1099–1145, L1215–1242). |
| Forces & velocity | `apply_force`, `apply_force_at_point`, `apply_impulse`, `apply_impulse_at_point`, `get_velocity`, `set_velocity`, `get_angular_velocity`, `set_angular_velocity` | All angles in degrees; converted internally to/from radians. |
| Sleep | `is_sleeping`, `wake`, `sleep` | Silent no-op / `false` for unknown handles. |
| Pose & kinematic | `get_body_state`, `get_body_interpolated(handle, alpha)`, `set_body_state(handle, x=None, y=None, rotation_deg=None, vx=None, vy=None)`, `set_kinematic_target(handle, tx, ty, trot_deg, dt)` | All kinematics use `RigidBodyBuilder::kinematic_velocity_based()`. |
| Simulation | `step(dt) -> (step_ms, active_count, sleeping_count, collider_count, events)` | Releases GIL via `py.detach(...)` while Rayon runs. `RawEvent = (started, is_sensor, handle_a, handle_b, nx, ny, px, py, impulse)`. |
| Introspection | `get_shape_bounds(handle) -> list[(min_x, min_y, max_x, max_y)]`, `contact_points() -> list[(x, y)]` | `get_shape_bounds` flushes `pending_query_colliders` first. |
| Spatial queries | `point_query(x, y, max_distance, layer, mask, group)`, `ray_cast(sx, sy, ex, ey, radius, layer, mask, group)`, `shape_cast(shape_kind, p0, p1, sx, sy, ex, ey, rotation_deg, layer, mask, group, exclude_handle=0)`, `area_query(min_x, min_y, max_x, max_y, layer, mask, group)`, `query_aabb_fast(min_x, min_y, max_x, max_y)` | Uses `broad_phase.as_query_pipeline(...)` ephemeral BVH pipeline. |
| Joints | `add_pin_joint(handle_a, handle_b, ax, ay, bx, by) -> u32`, `add_distance_joint(handle_a, handle_b, ax, ay, bx, by, rest_length, stiffness, damping) -> u32`, `remove_joint(joint_id)` | Pin = `RevoluteJointBuilder`; Distance = `SpringJointBuilder` (L1620). |

Internal Rust structs:
- `user_data: u128` bit layout (`pack_user_data`, L45–59): bits `0..32` owner handle (`u32`), `32..64` layer (`u32`), `64..96` mask (`u32`), `96..112` group (`u16`, `0` = none), `112..128` flags (`FLAG_ONE_WAY`, `FLAG_STATIC`, `FLAG_AREA`, `FLAG_SENSOR`).
- `PlyunitHooks`: implements `filter_contact_pair`, `filter_intersection_pair`, `modify_solver_contacts`.
- `PlyunitEventCollector`: records `CollisionEvent::Started`/`Stopped` into `Mutex<Vec<RawEvent>>`; `handle_contact_force_event` and `handle_soft_body_tear_event` are empty stubs.
- Unused fields allocated on every `NativePhysicsWorld`: `multibody_joint_set: MultibodyJointSet`, `soft_body_set: SoftBodySet`, `ccd_solver: CCDSolver` (no CCD-enabled body API exists).

### 1.3 Python `Physics` Service (`packages/plyunit/src/plyunit/services/physics/service.py`, 1332 lines)
Subclasses `ServiceUnit` (`name="Physics"`, tags `{"service", "physics"}`); subscribes to `app.on_fixed_update` in `on_attach` / disconnects in `on_detach`.
- **Records:** `RapierBodyRecord` (satisfies `BodyStateView`), `RapierAreaRecord` (satisfies `AreaStateView`).
- **Config:** `gravity` property + setter, `set_gravity`, `set_sleeping`, `set_iterations`, `set_damping`, `configure_space`, `install_one_way_handler`.
- **Lifecycle/registration:** `create_body`, `create_body_batch` (Python loop), `destroy_body`, `destroy_body_batch` (Python loop), `register_body`, `unregister_body`, `sync_body_shapes`, `register_area`, `unregister_area`, `destroy_area`, `sync_area_shapes`, `add_static`, `add_static_batch` (Python loop), `remove_static`, `clear_statics`, `get_static_shape_bounds`.
- **Control/state:** `get_body_state`, `set_body_state`, `get_position`, `get_rotation`, `apply_force`, `apply_force_at_point`, `apply_impulse`, `apply_impulse_at_point`, `get_velocity`, `set_velocity`, `get_angular_velocity`, `set_angular_velocity`, `is_body_sleeping`, `wake_body`, `sleep_body`.
- **Stepping & sync:** `step(dt)`, `_pre_step_sync(dt)`, `_post_step_sync()`, `_world_to_local_state`, `_dispatch_events`, `profile_enabled`, `last_step_profile` (`PhysicsStepProfile`).
- **Queries:** `point_query`, `ray_cast`, `shape_cast`, `area_query`, `query_aabb_fast`.
- **Joints:** `add_pin_joint`, `add_distance_joint`, `remove_joint`.
- **Introspection:** `iter_body_states`, `iter_dynamic_states`, `iter_area_states`, `iter_contact_points`, `body_count`, `area_count`, `static_count`, `get_bodies`, `get_areas`, `get_statics`.
- **One-way activation:** Only `StaticBody` with `isinstance(static.user_data, dict) and bool(static.user_data.get("is_one_way"))` gets `FLAG_ONE_WAY`; only active once `install_one_way_handler()` is called.
- **TransformStore sync:** Persistent Rust bindings in `NativePhysicsWorld.store_bindings` with Python refcount dict `self._bound_stores`; fallback unbound dicts `_unbound_dynamics`, `_unbound_kinematics`, `_unbound_areas`; notifies `@SpatialIndex` via `mark_dirty_many` + `flush_dirty`.

### 1.4 Components, Query Nodes, Types & Tilemap Bridge
- **`_node_component.py` (L1–97):** Base class `_PhysicsNodeComponent` — registers in `on_start()`, unregisters in `on_destroy()`, delegates `transform`/`parent`/`world_transform_lerp()`, exposes `remove_shape`/`clear_shapes`.
- **`physics_body.py` (L1–338):** `PhysicsBody` — `body_type`, `mass` (clamped `>= 0.01`), `shapes`, `filter`, `gravity_scale`, `linear_damping`, `angular_damping`, `fixed_rotation`; signals `on_collision_enter` (`CollisionInfo`) / `on_collision_exit` (`other`); `add_shape`, forces/impulses, `velocity`, `angular_velocity`, `is_sleeping`, `wake`, `sleep`, Godot-style `move_and_collide`, `move_and_slide`, `is_on_floor`, `is_on_wall`, `is_on_ceiling`, `get_last_slide_collision`.
- **`physics_area.py` (L1–115):** `PhysicsArea` — forces `shape.is_sensor = True` on `add_shape`; `filter`, `monitoring`, `monitorable`; signals `on_body_entered`, `on_body_exited`, `on_area_entered`, `on_area_exited`; `get_overlapping_bodies`, `get_overlapping_areas`, `has_overlapping_bodies`, `has_overlapping_areas`.
- **`debug_draw.py` (L1–506):** `PhysicsDebugDraw` — renders statics, bodies, areas, optional AABBs, contact points, and active `RayCast2D`/`ShapeCast2D` nodes into world-space pass `"physics_debug"` (`order=5`, `z=9999.0`), with optional `max_debug_shapes` / `max_contact_points` caps.
- **`nodes/raycast2d.py` (L1–145):** `RayCast2D(NodeUnit)` — `target_position`, `filter`, `radius`, `collide_with_bodies`, `collide_with_areas`, `exclude_parent`, `enabled`; `force_raycast_update`, `is_colliding`, `get_collider`, `get_collision_point`, `get_collision_normal`, `get_collision_fraction`.
- **`nodes/shapecast2d.py` (L1–158):** `ShapeCast2D(NodeUnit)` — `shape: CircleShape | BoxShape`, `target_position`, `filter`, `collide_with_bodies`, `collide_with_areas`, `exclude_parent`, `max_results`, `enabled`; `force_shapecast_update`, `is_colliding`, `get_collision_count`, `get_collider(i)`, `get_collision_point(i)`, `get_collision_normal(i)`, `get_collision_fraction(i)`.
- **`_types.py` (L1–434):** `BodyType`, `PhysicsHandle`, `JointHandle`, `ShapeCastHit`, `KinematicCollision`, `AABB`, `CollisionFilter`, `CollisionInfo`, `PhysicsShape`, `CircleShape`, `BoxShape`, `SegmentShape`, `PolygonShape`, `StaticBody`, `PhysicsStepProfile`, `PhysicsBodyCreateInfo`.
- **`exceptions.py` (L1–7):** `PhysicsError` (defined, **never raised anywhere**).
- **`services/tilemap/_physics_bridge.py` (L1–149):** `TileMapPhysicsBridge` — converts `BakedStaticBody` dicts to `StaticBody` (shifting box top-left offset by half size), calls `add_static_batch` / `remove_static` / `install_one_way_handler`.

---

## 2. Verified Bugs, Correctness Traps & Edge-Case Hazards

### Critical (Data Corruption / Silent Wrong Behavior)

1. **`[CONFIRMED]` Stale `TransformStore` slot indices in `NativePhysicsWorld.store_bindings` after swap-with-last `unbind` or `reparent`/`ensure_topo`**
   - **Evidence:**
     - `packages/plyunit-native/src/physics.rs` (`bind_transform_slot`, L748–765) caches raw `(handle: u32, slot: i32)` inside `self.store_bindings`.
     - `packages/plyunit-native/src/transform.rs` (`unbind_internal`, L517–524) uses swap-with-last (`relocate_slot(py, last, idx)`), updating `node._transform_index` and `ts._store_index`, and calls `ensure_topo`, which invokes `reassign_subtree_high` (L555–635) to move whole subtrees to new indices.
     - Neither `unbind_internal` nor `reassign_subtree_high` notifies `NativePhysicsWorld`.
   - **Impact:** Destroying or reparenting *any* earlier unrelated node in the scene silently leaves `NativePhysicsWorld` pointing at the wrong slot index. On subsequent `step()` calls, `sync_bound_kinematics` (L766–809) reads the wrong node's pose, and `sync_bound_dynamics` (L811–842) overwrites an unrelated node's transform (or drops updates if `slot >= count`, freezing the dynamic body visually).

2. **`[CONFIRMED]` Detach + reattach leaves `PhysicsBody` / `PhysicsArea` live with stale freed slot & store binding**
   - **Evidence:**
     - `packages/plyunit/src/plyunit/core/units/scene_unit.py` (`_detach_subtree`, L521–537) unbinds from `TransformStore` and calls `on_exit_tree()`, NOT `destroy_all_components()`.
     - `packages/plyunit/src/plyunit/services/physics/components/_node_component.py` (`on_start` / `on_destroy`, L72–97) only registers in `on_start` (runs once; guarded by `component._started`) and unregisters in `on_destroy`.
   - **Impact:** Detaching a physics node leaves it simulating in Rapier while reading/writing its old (now reused/freed) `TransformStore` slot; reattaching it to the same or another scene never rebinds its slot.

3. **`[CONFIRMED]` Dynamic `PhysicsBody` children never follow their parent body**
   - **Evidence:**
     - `packages/plyunit-native/src/transform.rs` (`apply_physics_world_pose`, L1239–1240; `apply_physics_state`, L885) sets `self.dirty[slot] = 0` and does NOT mark child slots dirty or set `recomputed[slot] = 1`.
     - `NativeTransformStore::sync` (L911, L920–927) resets `self.recomputed[..count].fill(0)` every call and only recomputes a child if `self.dirty[i] != 0` or `self.recomputed[parent_idx] != 0`.
   - **Impact:** Any child node attached to a dynamic `PhysicsBody` (e.g., `RayCast2D`, `ShapeCast2D`, child `SpriteRenderer`, hitboxes) stays frozen at its spawn world position/rotation unless manually dirtied every tick. Same for the unbound fallback path in `service.py` (`_post_step_sync`, L933–945).

4. **`[CONFIRMED]` `replace_shapes` is non-atomic — destroys all existing colliders before validating new shapes**
   - **Evidence:**
     - `packages/plyunit-native/src/physics.rs` (`replace_shapes`, L859–898) drains and removes every collider from `self.collider_set` (L870–879) *before* calling `build_collider` in a loop (L887–896). Unlike `add_body` (which rolls back the rigid body on `Err`), there is no pre-validation or rollback.
     - `packages/plyunit/src/plyunit/services/physics/service.py` (`sync_body_shapes` / `sync_area_shapes`, L591–606, L654–668) also mutates `record.shape_defs` and `record.filter` before the Rust call.
   - **Impact:** If the 2nd shape fails validation (e.g., `CircleShape(radius=0)` or collinear `PolygonShape`), the body is left partially rebuilt (or empty) while `record.shape_defs` holds the invalid list.

5. **`[CONFIRMED]` `CollisionEvent::Stopped` early-returns when a collider is already removed + dead refs leak inside `PhysicsArea._overlapping_bodies` / `_overlapping_areas`**
   - **Evidence:**
     - `packages/plyunit-native/src/physics.rs` (`handle_collision_event`, L190–195) returns early if `colliders.get(h1)` or `colliders.get(h2)` is `None`. When `replace_shapes` or `remove_body` deletes a collider, Rapier emits `CollisionEvent::Stopped(..., CollisionEventFlags::REMOVED)`. **`[HYPOTHESIS]`** If the collider is already absent from `ColliderSet` when the event fires, `Stopped` is dropped and `_active_collisions`/`_active_overlaps` retain a stale refcount > 0.
     - `packages/plyunit/src/plyunit/services/physics/service.py` (`_prune_handle_pairs`, L442–463; `destroy_body`, L514–534; `destroy_area`, L633–652) clears `_active_overlaps` and `_overlap_keys_by_handle` **without** removing the destroyed body/area from `other_area._overlapping_bodies` / `_overlapping_areas` or emitting `on_body_exited` / `on_area_exited`.
   - **Impact:** Destroying a body or area while overlapping a `PhysicsArea` leaks dead references inside `area.get_overlapping_bodies()` / `get_overlapping_areas()` forever.

6. **`[CONFIRMED]` Destroying a body inside `on_collision_enter` / `on_collision_exit` still emits the second half of the event on the destroyed object (and passes the dead `other`)**
   - **Evidence:** `packages/plyunit/src/plyunit/services/physics/service.py` (`_dispatch_events`, L1026–1064). During `on_fixed_update`, `SceneUnit._is_traversing` is `False`, so `body.destroy()` / `physics.destroy_body()` executes immediately (not deferred). After `a.on_collision_enter.emit(...)` runs, the code unconditionally executes `if isinstance(b, PhysicsBody) ...: b.on_collision_enter.emit(...)` without checking whether `a` or `b` was destroyed during `a`'s handler.

7. **`[CONFIRMED]` `CoefficientCombineRule::Multiply` hardcoded for both friction and restitution**
   - **Evidence:** `packages/plyunit-native/src/physics.rs` (`build_collider`, L342–345).
   - **Impact:** `PhysicsShape.elasticity` defaults to `0.0` (`_types.py`, L275). A bouncing ball (`elasticity=1.0`) hitting a default floor (`elasticity=0.0`) produces `1.0 * 0.0 = 0.0` (zero bounce). Same for friction (`0.9 * 0.0 = 0.0`). Rapier's own default is `Average`.

8. **`[CONFIRMED]` `CollisionFilter.group` silently truncated from `i32` to `u16` & Python/Rust filter disagreement**
   - **Evidence:**
     - `packages/plyunit-native/src/physics.rs` (`pack_user_data`, L53): `let g = (group as u16) as u128;`. Values like `65536` wrap to `0` ("no group"), `65537` aliases `1`, negative values wrap modulo `65536`.
     - `packages/plyunit/src/plyunit/services/physics/_types.py` (`CollisionFilter.can_collide_with`, L239): completely ignores `group`, contradicting `filters_can_collide` in Rust (`physics.rs`, L87–99).
     - `CollisionFilter` uses **OR** semantics (`(A.layer & B.mask) != 0 || (B.layer & A.mask) != 0`), diverging from Rapier's `InteractionGroups` (**AND** semantics). Note `docs/en/physics.md` and `_types.py` explicitly describe OR semantics as Godot-style, though Godot uses directional mask checks for detection.
     - `query_aabb_fast` (`physics.rs`, L1493–1495) delegates to `area_query(..., 0xFFFF_FFFF, 0xFFFF_FFFF, 0)`, which under OR semantics **excludes** any body whose `layer == 0` and `mask == 0`.

9. **`[CONFIRMED]` `add_distance_joint` is actually a `SpringJointBuilder` with silent `stiffness=1000.0` fallback and unrotated auto `rest_length`**
   - **Evidence:**
     - `packages/plyunit-native/src/physics.rs` (`add_distance_joint`, L1619–1623): `let effective_stiffness = if stiffness > 0.0 { stiffness } else { 1000.0 };` passed to `SpringJointBuilder::new(rest_length.max(0.0), effective_stiffness, damping.max(0.0))`.
     - `packages/plyunit/src/plyunit/services/physics/service.py` (`add_distance_joint`, L1257–1264): computes default `rest_length` as `hypot((sb[0] + anchor_b[0]) - (sa[0] + anchor_a[0]), ...)` without rotating `anchor_a`/`anchor_b` by `sa[2]`/`sb[2]`.
   - **Impact:** Default `stiffness=0.0` yields an unscaled elastic spring (not a rigid rod); negative `stiffness` silently becomes `1000.0`; rotated bodies produce wrong auto `rest_length`.

10. **`[CONFIRMED]` Orphan joint handles leaked in `NativePhysicsWorld.joints` when bodies are removed**
    - **Evidence:** `packages/plyunit-native/src/physics.rs` (`remove_body`, L844–857). `rigid_body_set.remove(..., &mut self.impulse_joint_set, ..., true)` destroys attached joints inside Rapier, but never removes their keys from `self.joints: HashMap<u32, ImpulseJointHandle>`.
    - **Secondary hazard:** `next_joint_handle += 1` (`u32`, non-wrapping) panics on overflow in debug builds / collides in release after `2^32 - 1` joints.

### High-Severity Geometry, Validation & Math Traps

11. **`[CONFIRMED]` Missing `NaN`/`Inf` guards across almost all entry points**
    - Only `Physics.set_body_state`, `set_velocity`, and `set_angular_velocity` call `_require_finite` (`service.py`, L761–796, L820–831).
    - **Unguarded:**
      - `PhysicsConfig.validate()` (`schema_config.py`, L55–64) — `float("nan") <= 0` is `False`; also does not validate `sleep_time_threshold >= 0` or `idle_speed_threshold >= 0`.
      - `Physics.step(dt)` (`service.py`, L853–855) — `if dt <= 0.0: return` lets `NaN` and `+Inf` through into Rust `step()` and `sync_bound_kinematics()` (`dx / dt`!). Direct Rust calls with `dt = 0.0` also divide by zero.
      - `set_gravity` (`physics.rs`, L603–618) — `NaN` fails `self.gravity.x == gx` every call, waking all sleeping bodies and poisoning the world.
      - `set_damping` / `set_sleeping`, `apply_force*`, `apply_impulse*`, `point_query`, `ray_cast`, `shape_cast`, `area_query`, `add_pin_joint`, `add_distance_joint`, `add_body`, `_encode_shape` (radius, width, height, vertices, friction, elasticity, offset, gravity_scale, linear/angular damping).
      - `CircleShape` (`physics.rs`, L274): `if p0 <= 0.0` is `false` for `NaN`, passing `f32::NAN` to `SharedShape::ball`.
      - `mass = NaN`: Python `max(float("nan"), 0.01)` returns `nan` (stored in `record.mass`), while Rust `f32::NAN.max(0.01)` returns `0.01` — silent divergence.

12. **`[CONFIRMED]` `BoxShape` corner radius inflation, silent zero/negative clamping, and ignored radius in casts/debug draw**
    - **Evidence:**
      - `packages/plyunit-native/src/physics.rs` (`build_shared_shape`, L279–290): `hw = (p0 * 0.5).max(1e-4)` silently clamps `width <= 0` / `height <= 0` instead of raising `ValueError`. For `p2 > hw` or `p2 > hh`, `(hw - p2).max(1e-4)` produces total width `2 * (1e-4 + p2) > p0`, inflating the box beyond declared dimensions. Negative `p2` silently produces a sharp cuboid.
      - `packages/plyunit/src/plyunit/services/physics/service.py` (`shape_cast`, L1145–1146) and `physics.rs` (L1375): `BoxShape.radius` is completely dropped during `shape_cast`, `ShapeCast2D`, `move_and_collide`, and `move_and_slide`.
      - `packages/plyunit/src/plyunit/services/physics/components/debug_draw.py` (L372–389): ignores `BoxShape.radius` when drawing.

13. **`[CONFIRMED]` `PolygonShape` silently convex-hulls concave/self-intersecting input; debug draw lies**
    - **Evidence:** `physics.rs` (`build_shared_shape`, L300–313) calls `SharedShape::convex_hull(&pts)` without checking convexity, self-intersection, or NaN/Inf vertices (`[HYPOTHESIS]` degenerate/NaN vertices may panic or yield invalid normals in `parry2d`). `PhysicsDebugDraw` (`debug_draw.py`, L415–437) draws the raw input vertices, not the actual convex hull.

14. **`[CONFIRMED]` Mass clamping mismatch and equal-per-shape distribution**
    - **Evidence:** `physics.rs` (`add_body`, L699–703; `replace_shapes`, L882–886; `build_collider`, L356–360). Total `mass.max(0.01)` is divided equally among non-sensor shapes *regardless of shape area*, then each shape is clamped again to `m.max(0.001)`. A body with `mass=0.01` and 20 solid shapes gets total mass `0.02`.
    - **`[HYPOTHESIS]`** A dynamic body with 0 solid shapes (empty `shapes=[]` or all `is_sensor=True`) passes `mass_per_shape = None` to Rapier, leaving zero mass/inertia unless Rapier assigns defaults; impulse/gravity response needs runtime verification.

15. **`[CONFIRMED]` World `damping > 1.0` explodes velocities**
    - **Evidence:** `physics.rs` (`step`, L1158–1166) computes `factor = world_damping.powf(dt)` with only `.max(0.0)` clamping (`set_damping`, L625). Values `> 1.0` exponentially amplify velocity every step. Runs in addition to per-body `linear_damping` / `angular_damping`.

16. **`[CONFIRMED]` `SegmentShape` zero-length / negative-radius silent handling**
    - **Evidence:** `physics.rs` (`build_shared_shape`, L291–299). Negative `radius` silently falls through to a zero-thickness `SharedShape::segment(a, b)` instead of raising `ValueError`. Zero-length segments (`a == b`) are not rejected (`[HYPOTHESIS]` possible degenerate capsule/segment normal or panic in `parry2d`).

### One-Way Platforms, Events, Queries & Kinematic Helpers

17. **`[CONFIRMED]` One-way platform limitations & silent no-op**
    - **Evidence:** `physics.rs` (`PlyunitHooks::modify_solver_contacts`, L137–162), `service.py` (`install_one_way_handler`, L287–288; `add_static`, L678–680).
    - Only `StaticBody` can be one-way (`PhysicsBody` kinematic moving platforms cannot).
    - Silently acts as a solid wall unless `install_one_way_handler()` is called (undocumented in `docs/en/physics.md`; only `TileMapNode.get_bridge()` calls it automatically).
    - Uses `if (f1 & FLAG_ONE_WAY) != 0 { 1.0 } else if (f2 & FLAG_ONE_WAY) != 0 { -1.0 }` — ignores the case where *both* colliders are one-way.
    - Hardcodes Y-down normal check `rigid.normal.y * direction > -0.5` (~60° cone); ignores relative velocity, prior-frame position, platform rotation, and Rapier's `context.update_as_oneway_platform(...)`.
    - **`[HYPOTHESIS]`** Side/bottom corner clipping or fast tunneling can snap bodies onto the top; cleared `solver_contacts` may still emit `CollisionEvent::Started`/`Stopped` because `filter_contact_pair` returned `Some(...)`.
    - Completely ignored by `ray_cast`, `shape_cast`, `move_and_collide`, and `move_and_slide`.

18. **`[CONFIRMED]` Collision event data truncation & origin-point drop**
    - **Evidence:** `physics.rs` (`handle_collision_event`, L202–213) reads only `pair.manifolds().first()` and `manifold.points.first()`. `CollisionInfo.points` can contain at most 1 point.
    - `service.py` (`_dispatch_events`, L1032): `pts = [(px, py)] if (px != 0.0 or py != 0.0) else []` silently drops a legitimate contact at exact world origin `(0.0, 0.0)`.
    - **`[HYPOTHESIS]`** On `CollisionEvent::Started`, `pt.data.impulse` may often be `0.0` depending on when `rapier2d 0.36.1` fires `handle_collision_event` relative to the solver (contact force events are unimplemented stub at `physics.rs`, L221–229).
    - `PhysicsBody` sensor shapes (`is_sensor=True` on a `PhysicsBody` or `StaticBody`) emit **zero** signals anywhere (`service.py`, L990–1024 only handles `Area+Body`, `Body+Area`, `Area+Area`).
    - `PhysicsArea` overlapping a `StaticBody` drops the event but still increments `_active_overlaps` and `arbiter_count`.
    - `PhysicsArea.monitorable` (`physics_area.py`, L32) is **never checked anywhere** in the codebase.
    - `PhysicsArea.monitoring = False` suppresses the signal but still increments `_active_overlaps` (`service.py`, L987–1003), so toggling `monitoring` back to `True` never emits enter for already-overlapping bodies.

19. **`[CONFIRMED]` `contact_points()` is NOT deduplicated despite `IPhysics` contract**
    - **Evidence:** `backends/ports/physics.py` (L314–316) promises *"deduplicated"*. `physics.rs` (`contact_points`, L1244–1262) pushes every `cp` with `cp.dist <= 0.0` directly without deduplication (also misses resting contacts with tiny positive penetration slop `dist > 0.0`).

20. **`[CONFIRMED]` Spatial query asymmetries & stale `co.position()` risk before `step()`**
    - **Evidence:**
      - `physics.rs` (`ray_cast` with `radius > 0`, L1353) uses default `ShapeCastOptions` (`stop_at_penetration = true`), while `shape_cast` (L1421) explicitly sets `opts.stop_at_penetration = false`.
      - `point_query` (L1303) and `ray_cast(radius > 0)` (L1367–1368) read `co.position()`, whereas `shape_cast` (L1431), `get_shape_bounds`, and `flush_broad_phase` compute `Self::collider_world_pose(co, &self.rigid_body_set)`. **`[HYPOTHESIS]`** Right after `add_body` / `set_body_state` (before `step()` propagates body poses), `point_query(max_distance > 0)` and `ray_cast(radius > 0)` may test against stale `co.position()`.
      - `ray_cast(radius > 0)` discards `hit.witness1`, so `RayCast2D.get_collision_point()` (`raycast2d.py`, L124–127) returns the swept ball center instead of the surface contact point.
      - `area_query` uses `qp.intersect_aabb_conservative(aabb)` — returns broad-phase AABB overlaps (false positives for circles/rotated boxes/segments/polygons), not exact shape intersections.
      - `ray_cast` uses `solid = true` (`physics.rs`, L1337); **`[HYPOTHESIS]`** rays starting inside a collider return `alpha = 0.0` with zero/arbitrary normal.
      - `set_body_state` on Rust `NativePhysicsWorld` (`physics.rs`, L1048, L1062) silently ignores single-axis calls where only `x` (without `y`) or only `vx` (without `vy`) is passed.
      - `add_body` does not reject duplicate `handle` IDs; `self.entries.insert(handle, ...)` overwrites and leaks the old Rapier rigid body + colliders permanently.
      - `set_body_state` updates `entry.prev_x = entry.x = nx`, suppressing interpolation in `PhysicsDebugDraw`, and does NOT update `NativeTransformStore` until the next `step()`.
      - `step()` rotation unwrapping (`physics.rs`, L1185–1192) wraps deltas `> 180°` per step backward (angular speeds `> 10800 deg/s` at 60 Hz).
      - `sync_bound_kinematics` computes `linvel = dx / dt` — teleporting a kinematic body or `PhysicsArea` in one tick creates extreme velocities and impulses instead of teleporting cleanly.
      - `PhysicsBody.filter` / `mass` / `fixed_rotation` / `gravity_scale` / `linear_damping` / `angular_damping` mutations after registration never auto-sync; `sync_body_shapes` / `replace_shapes` ignores changes to `gravity_scale`, `linear_damping`, `angular_damping`.

21. **`[CONFIRMED]` `move_and_collide`, `move_and_slide`, `RayCast2D`, `ShapeCast2D` bugs**
    - `physics_body.py`:
      - `_primary_cast_shape` (L175–182) uses only the first non-sensor `CircleShape | BoxShape` (ignores compound extra shapes, `SegmentShape`, `PolygonShape`).
      - `_apply_world_delta` (L184–197) adds world-space `(dx, dy)` directly to **local** `(lx, ly)` — breaks under rotated or scaled parents.
      - Sensor skip (`getattr(hit.collider, "monitoring", None) is not None`, L218) treats sensor shapes on `PhysicsBody` or `StaticBody` as solid walls.
      - `dx * nx + dy * ny >= -1e-5` (L217) compares an unnormalized displacement dot product, skipping valid micro-collisions when `hypot(dx, dy) <= 1e-5`.
      - `travel_frac = max(0.0, solid_hit.fraction - safe_margin / dist)` (L225) stalls whenever `dist <= safe_margin` (`0.08`).
      - `move_and_slide` (L293–318) lacks acute-corner crevice clamping, floor snap, stair auto-step, moving-platform carry, dynamic-body pushing, and `floor_max_angle_deg` clamping (`> 90` classifies walls as floors). Calling it on a `DYNAMIC` body bypasses velocity/solver via `set_body_state`.
    - `raycast2d.py` (L72–75) & `shapecast2d.py` (L68–76):
      - Checks only `if self.transform.dirty:` (misses dirty *parent*!), mutates `previous_world` via `recalc_world` (corrupts interpolation and hides dirty state from `TransformStore.sync()` / `SpatialIndex`), and ignores `world.scale`.
      - `ShapeCast2D` (L107–112) only passes the first parent component's `_physics_handle` as `exclude_handle`.
      - `PhysicsDebugDraw._submit_query_nodes` (`debug_draw.py`, L170–188) draws `ShapeCast2D` as a line from `_last_start` to `_last_end` (doesn't stop at hit point, doesn't draw swept shape).

22. **`[CONFIRMED]` `TileMapPhysicsBridge` / baker edge hazards**
    - `services/tilemap/_physics_bridge.py` (L103–107): defaults `physics_layer=0, physics_mask=0` (collides with nothing under OR semantics).
    - `services/tilemap/_physics_bridge.py` (L128–134) & `_physics_baker.py` (L163): circle default `radius=0.0` triggers `PyValueError("CircleShape radius must be > 0")` inside `add_static_batch`, aborting spawn partway; baker's empty-shape fallback emits `size=(0.0, 0.0)` box which Rust silently clamps to `1e-4` instead of skipping.
    - `services/tilemap/_physics_bridge.py` (L36): docstring falsely claims `physics` must expose `create_static_body(...)`.
    - `services/tilemap/_node.py` (L161): `destroy()` queries `self.one_or_none("@Physics")` (default scope `"mixed"`), inconsistent with `_PhysicsNodeComponent` (`scope="global"`).

### Divergences: `IPhysics` vs Implementation vs Docs

| Area | Documented / Contracted | Actual Source Code |
| --- | --- | --- |
| Backends & config | `docs/en/physics.md` & `docs/id/physics.md` (L1–262), `AGENTS.md`: `RapierConfig`, `PymunkConfig`, `--backend pymunk`, `uv sync --extra physics`, `scripts/lock_physics_backend.py`, `_build_lock.py` | Only `PhysicsConfig` (`schema_config.py`, L25–64) and Rust/Rapier2D exist; pymunk removed from `packages/plyunit/pyproject.toml` and `services/physics/`. |
| JSON config | `docs/en/configuration-schemas.md` (L49–60): `world_bounds`, `spatial_hash_dim`, `spatial_hash_count`, `enable_spatial_hash` | `AppConfig.from_dict` (`schema_config.py`, L390–394) only pops `"backend"`; all other Pymunk keys fail `PhysicsConfig.__init__` with `TypeError`. |
| `configure_space` | `backends/ports/physics.py` (L112–127) accepts 7 options | `service.py` (L266–285) silently discards 5 (`collision_slop`, `collision_bias`, `enable_spatial_hash`, `spatial_hash_dim`, `spatial_hash_count`). |
| `create_body` signature | `IPhysics.create_body` requires `mass`, `gravity_scale` | `Physics.create_body` defaults both to `1.0`. |
| `gravity` setter | Absent from `IPhysics` | Present on `Physics.gravity.setter` (`service.py`, L250–252). |
| `iter_contact_points` | Docstring: *"deduplicated"* | `physics.rs` (L1244–1262): not deduplicated. |
| `PhysicsStepProfile.arbiter_count` | Implies solver arbiters | Reports `len(_active_collisions) + len(_active_overlaps)` (`service.py`, L886). |
| `_native.pyi` | `NativeModule.physics` typed non-optional (L918–919) | Actually absent when built without `--rapier`. |
| `PhysicsError` | `services/physics/exceptions.py` | Never raised anywhere. |
| Dead leftovers | `benchmarks/physics_benchmark.py` (L67–70, L962–971, L309), `service.py` (L211–215), `physics_body.py` / `physics_area.py` (`_pm_body`, `_pm_shapes`), `example_physics.py` (L345) | Dead Pymunk CLI flags, unused `_kin_handles`/`_kin_slots`/`_dyn_handles`/`_dyn_slots` `NativeBuffer`s, unused `sync_kinematics_from_store`/`sync_dynamics_to_store` Rust methods, stale `"QuadTree"` comment, `PolygonShape` docstring citing pymunk. |

---

## 3. `rapier2d 0.36.1` Capabilities Not Exposed / Disabled & Performance Bottlenecks

### 3.1 Build / Feature-Flag Issues
- **`[CONFIRMED]` `simd8` enabled without AVX2 target flags:** `Cargo.toml` (L16) enables `simd8`, but `scripts/build_native_wsl.sh` (L68–73) omits `RUSTFLAGS="-C target-cpu=x86-64-v3"` (or `native`), and no `.cargo/config.toml` exists. Per `rapier2d` docs, `simd8` requires AVX2; on baseline SSE2 `x86_64-pc-windows-msvc`, 8-wide SIMD may be emulated and **slower** than default 4-wide SIMD. (`[HYPOTHESIS]` — benchmark required.)
- **Disabled Cargo features in `rapier2d 0.36.1`:** `serde-serialize` (rollback/save-load snapshots), `enhanced-determinism` (note: **mutually exclusive with `simd8`**), `profiler` (per-stage timings: broad-phase, narrow-phase, solver, CCD), `debug-render`, `f64` (double precision for large worlds).
- **`parallel` (Rayon):** Always active with no runtime toggle or thread-count control; small worlds may pay thread-sync overhead (`[HYPOTHESIS]`).

### 3.2 Unexposed `rapier2d 0.36.1` Runtime Features
- **CCD:** `CCDSolver` is allocated and stepped every tick, yet `ccd_enabled(true)`, `soft_ccd_prediction`, and `IntegrationParameters::max_ccd_substeps` (including `0` to disable CCD cost) are never exposed. Fast bodies tunnel through walls and thin segments.
- **Kinematic position-based bodies:** `RigidBodyBuilder::kinematic_position_based()` + `set_next_kinematic_position` / `set_next_kinematic_rotation` unexposed.
- **Per-body / collider knobs:** `can_sleep`, `additional_solver_iterations`, `dominance_group`, `lock_translations` (per-axis), `density`, `additional_mass`, custom `mass_properties`, `set_enabled`, `contact_skin`, `friction_combine_rule` / `restitution_combine_rule` (hardcoded `Multiply`), `contact_force_event_threshold` + `ActiveEvents::CONTACT_FORCE_EVENTS`, `solver_groups`, `InteractionGroups`.
- **`IntegrationParameters` knobs:** `num_internal_pgs_iterations`, `num_internal_stabilization_iterations`, `normalized_allowed_linear_error` (slop), `normalized_max_corrective_velocity`, `normalized_prediction_distance`, `contact_natural_frequency` / `contact_damping_ratio`, `joint_natural_frequency` / `joint_damping_ratio`, `warmstart_coefficient`, `min_island_size`, `max_ccd_substeps`, runtime `length_unit` setter.
- **Shapes (`SharedShape`):** `capsule_x`/`capsule_y` directly, `triangle`/`round_triangle`, `round_convex_hull`/`round_convex_polygon`, `convex_decomposition` / VHACD (for concave polygons), `polyline` (chain shapes without internal edge snagging on tilemaps), `heightfield`, `compound`, `halfspace`.
- **Joints:** `FixedJointBuilder`, `PrismaticJointBuilder`, `RopeJointBuilder`, `GenericJointBuilder`; limits, velocity/position motors, `motor_model`, `contacts_enabled`, runtime mutation, impulse/force readback; `MultibodyJointSet` (allocated & stepped every frame, completely unused).
- **Control module:** `KinematicCharacterController` (auto-step, slope climb/slide, ground snap, dynamic push impulses, `CharacterLength`) and `PidController`.
- **Soft bodies:** `SoftBodySet` allocated & stepped every frame, `handle_soft_body_tear_event` stubbed, zero API exposed.
- **`PhysicsHooks` / `EventHandler`:** `update_as_oneway_platform`, `tangent_velocity` (conveyor belts), per-pair friction/restitution overrides, `handle_contact_force_event`, multi-point manifolds, `on_collision_stay`, `CollisionEventFlags::REMOVED` handling.
- **Queries (`QueryPipeline` / `parry2d`):** Exact `intersect_shape`, early-exit closest-hit `cast_ray_and_get_normal`, `project_point` / feature query, `QueryFilter` flags/predicates (`exclude_sensors`, `only_dynamic`, `only_fixed`), `shape_cast` for `SegmentShape`/`PolygonShape`, `target_distance`, `compute_impact_geometry_on_penetration`, `witness2` & `status`.
- **Lifecycle / world utils:** True Rust batch creation/removal/state-read/force/raycast, `world.clear()`/`reset()`, `set_body_type()`, `set_body_properties()`, per-scene physics spaces / pause toggle.

### 3.3 Confirmed Performance Bottlenecks
1. **`InteractionGroups::all()` + `ActiveHooks::FILTER_CONTACT_PAIRS | FILTER_INTERSECTION_PAIR` on every collider (`physics.rs`, L342–348):** Disables Rapier's fast broad-phase bitmask rejection and forces `PlyunitHooks` dispatch on every pair.
2. **`QueryFilter::default()` + `Vec::contains` $O(N^2)$ deduplication (`physics.rs`, L1284, L1306, L1383, L1450, L1485):** Large `area_query`/`query_aabb_fast` calls scale quadratically in unique hits.
3. **`ray_cast` always collects & sorts all hits** instead of closest-hit BVH traversal.
4. **`Mutex<Vec<RawEvent>>` contention** in `PlyunitEventCollector` (`physics.rs`, L170) under Rayon `parallel` when many collisions start/stop simultaneously.
5. **Python-looped batch ops:** `create_body_batch`, `destroy_body_batch`, `add_static_batch` (`service.py`, L326–346, L536–538, L701–703) perform N separate FFI calls.
6. **Full `self.entries` iteration every `step()`** (`physics.rs`, L1187–1210), including all `BODY_STATIC` entries.
7. **Unbounded `pending_query_colliders` growth** before `step()` on repeated `set_body_state` calls (no dedup).
8. **Per-step `@SpatialIndex` lookup** (`service.py`, L920) and per-body FFI in `PhysicsDebugDraw` (`debug_draw.py`, L114–160, L456) plus full scene-tree DFS for `RayCast2D`/`ShapeCast2D` every frame.
9. **Unused `NativeBuffer` allocations** (`service.py`, L211–215) in `Physics.__init__`.
10. **`benchmarks/physics_benchmark.py` (L798–807):** In `bulk` mode, `_submit_world` performs one `get_body_state()` FFI call per body per frame.

---

## 4. Test Coverage Gaps

**Note on verification status:** Because `run_command` timed out waiting for permission, existing test files under `packages/plyunit/tests/` and `tests/` could not be listed or grepped. The following **are verified**:
- `packages/plyunit/pyproject.toml` (L42–48) explicitly **omits** `services/physics/components/debug_draw.py` and `backends/ports/*` from coverage.
- `packages/plyunit/tests/conftest.py` (L1–45) mocks `raylib` headlessly (`MagicMock`).
- `AGENTS.md` confirms there is no CI and no `cargo test` in the verification loop — **all 1646 lines of `packages/plyunit-native/src/physics.rs` are outside `pytest --cov`.**

**Target checklist to audit against existing tests (high-risk uncovered/under-tested paths):**
1. `TransformStore` swap-with-last `unbind` and `reparent`/`ensure_topo` with bound `PhysicsBody`/`PhysicsArea` nodes.
2. Detach + reattach of `PhysicsBody` / `PhysicsArea` across same or different scenes.
3. Dynamic `PhysicsBody` with non-physics child nodes (`SpriteRenderer`, `RayCast2D`, `ShapeCast2D`).
4. `replace_shapes` atomicity on invalid 2nd shape & stale `_active_collisions`/`_active_overlaps` after `replace_shapes`.
5. `destroy_body` / `destroy_area` during `on_collision_enter`, `on_collision_exit`, `on_body_entered`, and while overlapping a `PhysicsArea` (`_overlapping_bodies` leak).
6. `CollisionFilter.group` > `65535` / `< 0` and `CollisionFilter.can_collide_with()` parity with Rust.
7. `NaN`/`Inf`/`0` inputs to `step`, `set_gravity`, `set_damping`, `set_sleeping`, `apply_force*`, `apply_impulse*`, `CircleShape`, `BoxShape`, `SegmentShape`, `PolygonShape`, `PhysicsConfig.validate()`.
8. `BoxShape` with `radius > min(width, height) / 2` and `shape_cast` with rounded `BoxShape`.
9. `SegmentShape` negative radius / zero length.
10. `PolygonShape` concave / self-intersecting / CW / collinear / NaN vertices.
11. `mass` distribution and clamping with 20+ solid shapes, 0 solid shapes (all sensors), and `mass = NaN`.
12. `damping > 1.0`, `sleep_time_threshold` negative/NaN/Inf, `idle_speed_threshold = 0.0`.
13. One-way platforms: forgotten `install_one_way_handler()`, kinematic platform, both colliders one-way, corner/tunneling from below, `CollisionEvent` emission when cleared, `move_and_slide` / `RayCast2D` interaction.
14. Collision contact at exact `(0.0, 0.0)`, multi-point box-on-floor manifold, `total_impulse` on `Started`, `PhysicsBody` sensor shapes, `PhysicsArea` vs `StaticBody`, `monitorable=False`, `monitoring` toggle while overlapping.
15. `contact_points()` deduplication vs `IPhysics` docstring and resting slop contacts.
16. `point_query(max_distance > 0)` and `ray_cast(radius > 0)` immediately after `add_body` / `set_body_state` before `step()`.
17. `add_distance_joint` with `stiffness=0.0`, rotated bodies with `rest_length=None`, orphan joint cleanup after `remove_body`, self-joint `add_pin_joint(a, a)`.
18. `move_and_collide`/`move_and_slide` with rotated/scaled parent, sensor shape on `PhysicsBody`/`StaticBody`, micro-steps `< 0.08`, acute V-corner, `floor_max_angle_deg > 90`.
19. `RayCast2D`/`ShapeCast2D` with dirty parent (clean child), scaled node, parent with both `PhysicsBody` and `PhysicsArea`, ray starting inside solid collider.
20. `TileMapPhysicsBridge` with default `layer=0, mask=0`, `circle radius=0.0`, empty-shape fallback box `(0, 0)`.
21. Rust `NativePhysicsWorld.set_body_state` with single-axis `x=` or `vx=`, duplicate `add_body` handle, `dt=0` on `set_kinematic_target`.
22. `simd8` vs default 4-wide SIMD and `parallel` vs single-thread throughput benchmarks.

---

## 5. Stress, Verification & Bug-Hunting Experiment Matrix (30 Experiments)

| # | Experiment | Code Path(s) | Failure Mode / Hypothesis | Pass/Fail Oracle |
| --- | --- | --- | --- | --- |
| 1 | **Swap-with-last slot corruption** | `physics.rs:748-842`, `transform.rs:517-524` | Destroying node 0 shifts dynamic body N into slot 0; physics writes to wrong node | Dynamic body's `node.transform.world` stays synced to `physics.get_position(h)`; unrelated nodes stay stationary |
| 2 | **Reparent topo reassignment corruption** | `transform.rs:555-635`, `physics.rs:748-842` | Reparenting a physics node under a higher-index parent invalidates `store_bindings` | Bound dynamic/kinematic nodes continue tracking exact body poses after reparent |
| 3 | **Detach + reattach ghost body** | `scene_unit.py:521-537`, `_node_component.py:72-97` | Detached node keeps stepping in Rapier and overwriting old slot; reattach fails to rebind | Either body pauses/unbinds cleanly or rebinds to new slot on reattach with zero slot corruption |
| 4 | **Child attached to dynamic body** | `transform.rs:1239-1240, 911-927` | Child `SpriteRenderer` / `RayCast2D` freezes at spawn pose | Child `world.position` equals `parent.world.position + rotated(local.position)` after 10 steps |
| 5 | **Non-atomic `replace_shapes` rollback** | `physics.rs:859-898`, `service.py:591-606` | Valid shape 0 + invalid shape 1 leaves body emptied/corrupted | Body retains original valid colliders and `record.shape_defs` unchanged after `ValueError` |
| 6 | **Destroy overlapping body inside `PhysicsArea`** | `service.py:442-463, 514-534`, `physics_area.py` | Dead `PhysicsBody` leaks forever in `area._overlapping_bodies` | `area.has_overlapping_bodies() == False` and no dead refs remain after `destroy_body` |
| 7 | **Destroy body inside `on_collision_enter`** | `service.py:1026-1064` | Second callback fires on destroyed `b` or passes dead `a` | No signal emitted on/with already-destroyed body |
| 8 | **`replace_shapes` while colliding** | `physics.rs:190-195, 870-879` | Early-return drops `Stopped(REMOVED)`, leaking refcount in `_active_collisions` / `_active_overlaps` | `last_step_profile.arbiter_count == 0` after shape swap separates pair |
| 9 | **`group` > 65535 & negative group parity** | `physics.rs:53, 87-99`, `_types.py:239` | `group=65536` wraps to `0`; `65537` aliases `1`; `can_collide_with` ignores `group` | Identical collision outcomes between Rust and `CollisionFilter.can_collide_with()` for `group in {0, 1, -1, 65535, 65536, 65537}` |
| 10 | **Restitution/friction combine rule trap** | `physics.rs:342-345` | Bouncy ball (`elasticity=1.0`) hits default floor (`0.0`) with zero bounce | Documented/expected rebound height (currently `0.0` under `Multiply`) |
| 11 | **High-speed bullet tunneling (no CCD)** | `physics.rs:439, 1181` (no `ccd_enabled`) | Thin `SegmentShape` or 4px wall missed at 3000 px/s @ 60 Hz | Measure tunneling rate vs speed/thickness; document threshold where CCD is mandatory |
| 12 | **`NaN`/`Inf` fuzz sweep** | `schema_config.py:55-64`, `service.py:853-855`, `physics.rs` | `step(NaN)`, `set_gravity(NaN, 0)`, `CircleShape(radius=NaN)`, `mass=NaN`, `apply_impulse(Inf, 0)` poison simulation | Either clean `ValueError` raised or finite state preserved (currently poisons world) |
| 13 | **`BoxShape` corner radius > half-extent** | `physics.rs:279-290` | `BoxShape(width=20, height=20, radius=15)` inflates AABB to `~30x30` | `get_shape_bounds()` matches declared `(20, 20)` or raises `ValueError` |
| 14 | **Rounded `BoxShape` vs `shape_cast`** | `service.py:1145-1146`, `physics.rs:1375` | Cast misses/hits corners differently than simulated collider | `shape_cast` matches simulated contact fraction within `1e-3` |
| 15 | **Degenerate `SegmentShape` & `PolygonShape`** | `physics.rs:291-313` | `a==b`, negative radius, concave/CW/collinear/NaN polygons | No Rust panic; hull matches debug-draw or rejects invalid input |
| 16 | **Mass clamp with 20 solid shapes / 0 solid shapes** | `physics.rs:699-703, 356-360` | 20-shape body with `mass=0.01` becomes `0.02`; 0-solid-shape dynamic body behavior unknown | Measured effective acceleration `a = F / m` equals expected `m` |
| 17 | **World `damping > 1.0` & sleep edge cases** | `physics.rs:625-650, 1158-1166` | `damping=1.5` explodes speed exponentially; `set_sleeping(True, -1)` disables sleep silently; `idle_speed_threshold=0` | Bounded velocity / clear validation error / sleep triggers as expected |
| 18 | **One-way platform matrix** | `physics.rs:137-162`, `service.py:678-680` | Without `install_one_way_handler()`, acts solid; upward corner clip; `CollisionEvent` emission when cleared; two one-way colliders | Body passes up cleanly without `on_collision_enter`, lands from above, fails cleanly if misconfigured |
| 19 | **Contact at `(0, 0)` & multi-point manifold** | `physics.rs:202-213`, `service.py:1032` | Contact at origin gives `points=[]`; flat box reports only 1 point instead of 2; `total_impulse` on `Started` may be `0.0` | Record actual `points` count, origin handling, and `total_impulse > 0` on landing |
| 20 | **Sensor matrix (`PhysicsBody` sensor, `Area` vs `Static`, `monitorable=False`)** | `service.py:990-1024`, `physics_area.py:31-32` | Body sensor emits nothing; `Area+Static` leaks `_active_overlaps`; `monitorable=False` ignored | Signal parity and clean `_active_overlaps` count across all 4 pairs |
| 21 | **Pre-`step()` query staleness** | `physics.rs:463-478, 1303, 1367-1368, 1431` | `point_query(max_distance>0)` and `ray_cast(radius>0)` after `set_body_state` before `step()` hit old pose | Query hits match new teleported pose identically to `shape_cast` |
| 22 | **`ray_cast(radius>0)` vs `shape_cast` & inside-start ray** | `physics.rs:1337, 1353, 1421`, `raycast2d.py:124-127` | Divergent `stop_at_penetration`; `RayCast2D` returns ball center, not surface point; inside ray normal | Identical fraction/normal semantics; verified witness point vs center offset |
| 23 | **`query_aabb_fast` with `(layer=0, mask=0)` & conservative false positives** | `physics.rs:1469-1495` | Body with `(0, 0)` omitted from `query_aabb_fast`; rotated box / circle outside query AABB still returned | Documented discrepancy rate vs exact shape overlap |
| 24 | **`add_distance_joint` spring stretch & rotated `rest_length=None`** | `physics.rs:1619-1623`, `service.py:1257-1264` | `stiffness=0.0` stretches under load; rotated bodies compute wrong auto `rest_length`; `add_pin_joint(a, a)` panic test | Measured stretch % under 10x gravity; auto `rest_length` equals world anchor distance |
| 25 | **Orphan joint map leak soak test** | `physics.rs:844-857, 1557-1635` | Spawn/destroy 50,000 jointed body pairs; `self.joints` grows monotonically | Track RSS / memory growth and confirm `remove_body` prunes `self.joints` |
| 26 | **`move_and_collide` / `move_and_slide` stress** | `physics_body.py:175-318` | Rotated/scaled parent moves wrong way; sensor on `PhysicsBody`/`StaticBody` blocks movement; micro-step `< 0.08` stalls; acute V-corner oscillates | Exact world delta, sensor pass-through, smooth corner stop |
| 27 | **`RayCast2D` / `ShapeCast2D` dirty-parent & interpolation** | `raycast2d.py:72-75`, `shapecast2d.py:68-76` | Moving parent (clean child) leaves ray cast at old pose; calling `recalc_world` corrupts `previous_world` | Endpoints match parent's new pose; `previous_world` preserved |
| 28 | **`TileMapPhysicsBridge` bad-shape abort & default filter** | `_physics_bridge.py:103-134`, `_physics_baker.py:163` | Default `(0, 0)` filter collides with nothing; circle `radius=0.0` aborts batch halfway | Validated spawn count and non-zero collision detection |
| 29 | **Scale stress: $O(N^2)$ query dedup + `Mutex` event storm + `contact_points()`** | `physics.rs:170, 1244-1262, 1284, 1485` | 2,000–5,000 bodies colliding simultaneously + large `area_query` + `PhysicsDebugDraw` | Measure p95 `step_ms`, `collision_dispatch_ms`, `area_query` ms, `contact_points()` duplicate % |
| 30 | **ABI / SIMD / Rayon A/B benchmark** | `Cargo.toml:16`, `build_native_wsl.sh:68-73` | `simd8` without AVX2 slower than 4-wide SIMD; `parallel` overhead hurts < 200 bodies | Compare `step_ms` matrix across `{default, simd8-no-avx2, simd8-avx2} x {single, parallel}` at N = 50, 500, 2000, 5000 |

---

*Prepared for direct saving to `docs/research/rapier-plyunit-limits-audit.md`.*