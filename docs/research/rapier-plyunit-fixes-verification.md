# Plyunit + Rapier2D Physics Fixes & Verification Report

Follow-up to [rapier-plyunit-limits-audit.md](rapier-plyunit-limits-audit.md). Documents every fix implemented, the primary source locations modified, verification results across unit tests and the 34-example physics suite, and items intentionally deferred.

- **Verification timestamp:** `2026-12-26T03:09:25+00:00`
- **Environment:** Python `3.13.14` (`Windows-10-10.0.19045-SP0`), native module `0.4.0-rapier2d-0.36.1` (`packages/plyunit/src/plyunit/_native.pyd`, cross-compiled via `bash ./scripts/build_native_wsl.sh --rapier` in WSL Debian)
- **Local crate primary sources referenced:** `rapier2d-0.36.1`, `parry2d-0.31.1`

---

## 1. Before vs After Summary

| Metric | Baseline (32 examples) | After Fixes (34 examples) |
| --- | ---: | ---: |
| `PASS` | 4 | **23** |
| `KNOWN_LIMIT` | 6 | **11** |
| `BUG` | 21 | **0** |
| `CRASH` | 1 | **0** |
| `SKIP` | 0 | **0** |

- `uv run pytest`: **1252 passed in 21.15s** (coverage gate `>= 85%` passed).
- `uv run python examples/physics/runner.py --verify-all --timeout 20 --strict`: **exit code 0** (`PASS=23, KNOWN_LIMIT=11, BUG=0, CRASH=0, SKIP=0`).
- New examples added and verified:
  - `33` `collision-combine-rules` (`examples/physics/collision/combine_rules_and_oneway_kinematic.py`)
  - `34` `lifecycle-detach-sensors` (`examples/physics/lifecycle/detach_reattach_and_sensors.py`)
- Lint & typecheck:
  - Touched engine files (`packages/plyunit/src/...`): `ruff` **0 errors**, `pyrefly` **0 errors** (17 `unnecessary-type-conversion` warnings, 3 suppressed).
  - New examples `33` & `34`: `ruff` **0 errors**.
- Native unit test link disclosure:
  - `cargo test --no-default-features --features rapier --lib` compiles cleanly, but linking fails under Linux (`rust-lld: error: undefined symbol: PyTuple_Type`, etc.) because `pyo3` uses `features = ["extension-module", "abi3-py313"]` in `Cargo.toml`, which omits `libpython`. All Rust paths are exercised end-to-end through the compiled `.pyd` by `pytest` and the 34-example suite.

---

## 2. Primary-Source Fix Mapping

| Audit Finding | Primary Source Locations | Fix Implemented | Verified Check(s) |
| --- | --- | --- | --- |
| **#1** Swap-with-last & reparent `store_bindings` corruption | `packages/plyunit-native/src/transform.rs` (`NEXT_STORE_ID` L47, `store_id` L73, `slot_ids`/`id_to_slot` L80–81, `unbind_internal` L465–516, `reassign_subtree_high` L558–644, `store_id()` L1229, `slot_of_id()` L1247); `packages/plyunit-native/src/physics.rs` | Keyed bindings by `(store_id, handle, slot_id)` using monotonic per-slot IDs instead of raw indices. | `19 lifecycle-transform-slots` (**PASS**, err=0.0), `test_transform_store_swap_unbind_and_reparent_bindings` |
| **#2** Detach/reattach ghost body & stale slot | `core/components/component.py`; `core/units/scene_unit.py` (`_attach_subtree`, `_detach_subtree`); `services/physics/components/_node_component.py`; `services/physics/service.py` (`set_body_active` L870, `pause_node_component` L878, `resume_node_component` L890); `physics.rs` (`set_body_active` L1462) | `on_exit_tree` unbinds `TransformStore` slot and pauses simulation while keeping handle/velocity/shapes/joints; `on_enter_tree` rebinds and resumes (or transfers across different `Physics` services). Permanent unregister runs only in `on_destroy`. | `20 lifecycle-detach-reattach` (**PASS**), `34 lifecycle-detach-sensors` (**PASS**) |
| **#3** Dynamic body children frozen at spawn pose | `transform.rs` (`apply_physics_state` L899, `apply_physics_world_pose` L1260); `service.py` (`_post_step_sync`) | Marked direct children `dirty = 1` whenever physics writes a parent pose on both bound and unbound sync paths. | `18 kinematics-teleport-interp` (`parent_y=113.4, child_y=133.4, err=0.0px`) |
| **#4** Non-atomic `replace_shapes` | `physics.rs` (`build_colliders_atomic` L771); `service.py` (`sync_body_shapes`, `sync_area_shapes`) | Validate and construct all replacement colliders before draining old ones; mutate Python record fields only after Rust succeeds. | `22 lifecycle-shapes-tilemap` (**PASS**), `test_replace_shapes_atomic_and_orphan_joint_cleanup` |
| **#5** `Stopped(REMOVED)` drop & `PhysicsArea` dead ref leak | `physics.rs` (`PlyunitEventCollector` L280, `handle_collision_event` L311); `service.py` (`_prune_handle_pairs` L540) | Tracked collider metadata so `Stopped(REMOVED)` is never dropped; pruned destroyed refs from `PhysicsArea` overlap sets and emitted exit signals. | `21 lifecycle-callback-destroy` (**PASS**), `22 lifecycle-shapes-tilemap` (`before=1, after=0`) |
| **#6** Second callback fires on destroyed peer | `service.py` (`_dispatch_events` L1290) | Re-checked `_is_target_live` between dispatching `a` and `b`. | `21 lifecycle-callback-destroy` (`anomalies=0`) |
| **#7** Hardcoded `Multiply` combine rule | `services/physics/_types.py` (`CombineRule`); `service.py` (`_encode_shape` L89, 11-tuple `ShapeSpec`); `physics.rs` | Default changed `Multiply` -> `Average` (Rapier default); exposed explicit per-shape `friction_combine` and `elasticity_combine` supporting all 6 Rapier rules. | `02 collision-restitution-friction` (**PASS**), `33 collision-combine-rules` (**PASS**), `test_combine_rules_average_default_and_overrides` |
| **#8** `group` truncated to `u16` & Python/Rust mismatch | `physics.rs` (`require_group_u16` L96); `_types.py` (`CollisionFilter.__post_init__`, `can_collide_with`) | Strictly validated `group` to `[0, 65535]` in Python and Rust; aligned `CollisionFilter.can_collide_with()` with Rust `group` + OR layer/mask semantics. | `04 collision-filter-matrix` (**PASS**), `test_filter_group_u16_validation_and_python_parity` |
| **#9** `add_distance_joint` silent `stiffness=1000` & unrotated auto `rest_length` | `physics.rs`; `service.py` (`_rotated_anchor` L194) | Strictly reject `stiffness <= 0` and non-finite inputs with `PhysicsValidationError`; rotated anchors when computing default `rest_length`. | `12 joints-distance-spring` (validation & rotated auto-length **PASS**), `test_distance_joint_strict_stiffness_and_rotated_auto_len` |
| **#10** Orphan joint handles leaked in `self.joints` | `physics.rs` (`detach_body_joints` L954, `joint_count` L2368) | Added reverse `joint_bodies` / `body_joints` tracking pruned on `remove_body`; monotonic `next_joint_id`. | `14 joints-orphan-joint-soak` (`remaining_joints=0`, RSS delta=0 KB) |
| **#11** Missing `NaN`/`Inf`/bounds guards | `physics.rs` (`require_finite` L53); `core/schema_config.py`; `services/physics/exceptions.py` (`PhysicsValidationError`); `service.py` | Added strict `PhysicsValidationError(PhysicsError, ValueError)` across config, step, gravity, damping (`[0, 1]`), sleep thresholds, impulses/forces, joints, and shape builders; wrapped native `ValueError` to `PhysicsValidationError`. | `25 stress-extreme-scale` (**PASS**), `28 bugs-nan-inf-fuzz` (**PASS**), `test_config_strict_and_damping_bounds` |
| **#12** `BoxShape` radius inflation & ignored in cast/draw | `physics.rs`; `service.py` (`shape_cast` L1568); `components/debug_draw.py` | Rejected `width/height <= 0` and `radius > min(width, height) / 2`; forwarded `p2` (`BoxShape.radius`) into `shape_cast` and rendered `roundness` in `PhysicsDebugDraw`. | `01 collision-shapes-gallery` (`err=0.0`), `09 queries-shapecast-vs-collider` (`mismatch=0.00px`), `29 bugs-degenerate-geometry` (**PASS**) |
| **#13** `PolygonShape` silent hull / `PanicException` | `physics.rs` (`validate_and_normalize_convex_polygon` L472) | Deduped duplicate vertices, normalized CW -> CCW, rejected collinear, concave, and self-intersecting polygons with `PhysicsValidationError` inside `catch_unwind`. | `29 bugs-degenerate-geometry` (**PASS**), `test_polygon_and_geometry_validation_no_panic` |
| **#14** Equal-per-shape mass & clamping mismatch | `physics.rs` | Distributed total mass proportionally to shape area (`max(1e-6)`) rather than equally with per-shape `0.001` clamp. | `24 stress-mass-ratio` (`mass_clamp_20_solid_shapes` **PASS**, effective mass=0.0100) |
| **#15** World `damping > 1.0` explosion | `physics.rs`; `core/schema_config.py`; `service.py` | Enforced `damping` in `[0.0, 1.0]` and finite. | `25 stress-extreme-scale` (`world_damping_gt_1_rejected` **PASS**) |
| **#16** `SegmentShape` negative radius / zero length | `physics.rs` | Rejected `radius < 0` and zero-length segments (`a == b`). | `29 bugs-degenerate-geometry` (**PASS**) |
| **#17** One-way platforms: silent no-op, static-only, unrotated, pass-through events | `physics.rs` (`PlyunitHooks::modify_solver_contacts` L216, `PlyunitEventCollector` L311); `service.py` (`install_one_way_handler` L401); `_types.py` (`is_one_way`) | Auto-active per collider on both `StaticBody` and `KINEMATIC` `PhysicsBody` (`install_one_way_handler()` retained as idempotent no-op). Uses rotation-aware `update_as_oneway_platform` (mirrored 3-state machine for `collider2`/dual). Suppresses pass-through enter events including separating kinematic exit (`(v_other - v_ow).dot(up) > 1e-3`). Added opt-in `exclude_one_way: bool = False` on queries. | `05 collision-one-way-platforms` (**PASS**), `33 collision-combine-rules` (`enters_on_passthrough=0`, rotated 30° **PASS**) |
| **#18** Origin `(0, 0)` drop & sensor matrix bugs | `service.py` (`_dispatch_events` L1290, `_sync_area_monitoring` L920); `components/physics_area.py` | Preserved `(0, 0)` contact when normal is non-zero; emitted `PhysicsBody` sensor signals (`total_impulse=0.0`); respected `monitorable=False`; skipped `(Area, StaticBody)` in `_active_overlaps`; tracked raw overlaps while `monitoring=False` and emitted enter on `False -> True`. | `10 queries-sensor-raynodes` (**PASS**), `30 bugs-contacts-config` (`service_origin_contact_preserved` **PASS**), `34 lifecycle-detach-sensors` (**PASS**) |
| **#19** `contact_points()` not deduplicated | `physics.rs` | Deduplicated via `HashSet<(i32, i32)>` with `cp.dist <= 0.01`. | `27 stress-query-event-storm` (`contact_dups=0` at N=100/400/800) |
| **#20** Query asymmetries, `witness1`, `area_query`, `query_aabb_fast`, single-axis `set_body_state`, duplicate handle, 180° interp | `physics.rs` (`ray_cast_detailed` L1932, `area_query` L2177, `query_aabb_fast` L2229); `transform.rs` (`lerp_world` L1041); `service.py` (`ray_cast_detailed` L1505, `shape_cast` L1568) | Added `ray_cast_detailed` returning `witness1`; exact `area_query` via `parry2d::query::intersection_test` (`ShapeIntersection.intersecting`); `query_aabb_fast` bypasses filter; `HashSet` dedup & `collider_world_pose` across queries; `compute_impact_geometry_on_penetration = true` & `stop_at_penetration` on `shape_cast`; single-axis `set_body_state`; duplicate handle rejection; shortest-arc `lerp_world`; `pending_query_set` dedup. | `07 queries-point-aabb` (**PASS**), `08 queries-raycast-sweep` (witness **PASS**), `18 kinematics-teleport-interp` (**PASS**), `31 native-api-edge-cases` (**PASS**), `test_area_query_exact_and_query_aabb_fast_zero_filter` |
| **#21** `move_and_collide`, `move_and_slide`, `RayCast2D`, `ShapeCast2D`, debug draw | `components/physics_body.py`; `nodes/raycast2d.py`; `nodes/shapecast2d.py`; `components/debug_draw.py` | Fixed rotated/scaled `_apply_world_delta`, normalized dot product, `stop_at_penetration=False` + `exclude_sensors=True`, `floor_max_angle_deg` clamp `[0, 90]`, read-only ancestor-walking `_read_world_pose`, `RayCast2D` via `ray_cast_detailed`, multi-component parent filtering in `ShapeCast2D`, rounded box & hit-clamped `ShapeCast2D` rendering. | `10 queries-sensor-raynodes` (**PASS**), `16 kinematics-move-and-collide` (delta/sensor/microstep **PASS**), `17 kinematics-move-and-slide` (clamp/slopes **PASS**) |
| **#22** `TileMap` defaults & non-atomic spawn | `services/tilemap/_physics_bridge.py`; `_physics_baker.py`; `_node.py` | Changed defaults to `physics_layer=1, physics_mask=0xFFFFFFFF`; baker skips `shape is None`; bridge validates all shapes atomically before `add_static_batch`; `destroy()` / `get_bridge()` use `scope="global"`. | `22 lifecycle-shapes-tilemap` (**PASS**), `test_physics_bridge.py` |
| **Legacy Pymunk cleanup & docs** | `backends/ports/physics.py` (`configure_space`); `core/schema_config.py`; `docs/en/` & `docs/id/` (`physics.md`, `configuration-schemas.md`, `getting-started.md`, `index.md`) | Removed `pymunk` options from `configure_space` and `AppConfig.from_dict` (strict rejection); removed unused `NativeBuffer`s and legacy Rust sync methods; synced bilingual docs; kept `RawEvent` as 9-tuple and grew `ShapeSpec` to 11-tuple. | `30 bugs-contacts-config` (config **PASS**), `31 native-api-edge-cases` (9-tuple **PASS**) |

---

## 3. Remaining `KNOWN_LIMIT` Items (11 of 34)

These are documented engine/solver characteristics or intentionally deferred items rather than bugs or crashes:

1. `03 collision-stacking-pyramids` — 40-box single column drifts at `iterations=1` (`276.1px`); stable at `iterations=4` and `8` (`0.0px`).
2. `08 queries-raycast-sweep` — ray starting inside a solid collider returns `alpha=0.0`, `normal=(0.0, 0.0)` (`parry2d` `solid=true` behavior).
3. `12 joints-distance-spring` — `SpringJointBuilder` stretches under low stiffness (`100` -> `+158.7%`, `1000` -> `+16.8%`, `50000` -> `+0.3%`). Validation (`<= 0`) and rotated auto `rest_length` pass.
4. `15 kinematics-moving-platforms` — no built-in moving-platform carry solver (`crate_x=0.0px` when platform translates `178px`).
5. `16 kinematics-move-and-collide` — `PolygonShape` is not supported as a kinematic cast shape (`CircleShape` / `BoxShape` only).
6. `17 kinematics-move-and-slide` — calling `move_and_slide` on a `DYNAMIC` body bypasses solver velocity via `set_body_state`.
7. `23 stress-body-storm` — `1000` bodies @ 60Hz (`<= 16.6ms` p95), `2000` @ 30Hz (`<= 33.3ms` p95), cap `8000` reached cleanly.
8. `24 stress-mass-ratio` — mass ratio `1:1000+` shows `6.02px` floor penetration under default solver iterations (`1:10=0.09px`, `1:100=0.80px`).
9. `27 stress-query-event-storm` — `area_query` grew `37.9x` for `8.0x` N due to exact `intersection_test` + `HashSet` dedup (`contact_dups=0` across all sizes).
10. `30 bugs-contacts-config` — `CollisionInfo.points` reports 1 point per event, and `total_impulse` is `0.0` on `CollisionEvent::Started` (`rapier2d` event timing; contact force events unexposed).
11. `32 native-vs-wrapper-overhead` — at N=2500: native `4.516ms`, bulk `4.955ms` (`1.10x`), component `40.526ms` (`8.97x`).

---

## 4. Intentionally Deferred Items

- **`simd8` / AVX2 target flags & `enhanced-determinism` / Rayon A/B benchmarking** (`Cargo.toml` / `scripts/build_native_wsl.sh`).
- **Exposing explicit CCD (`ccd_enabled`, `max_ccd_substeps`)** (`rapier2d 0.36.1` default speculative contacts already prevented tunneling up to `100000 px/s` in `06 collision-tunneling-ccd`).
- **New joint types** (`FixedJoint`, `PrismaticJoint`, `RopeJoint`, `GenericJoint`, motors/limits) and soft bodies / `MultibodyJointSet`.
- **Contact force event threshold (`total_impulse` on `Started`) and multi-point manifold serialization.**
- **`benchmarks/physics_benchmark.py` legacy Pymunk CLI/variable names** (no behavioral impact on engine).
- **Stale explanatory prose notes** in `examples/physics/lifecycle/transform_slot_corruption.py` and `examples/physics/bugs/nan_inf_fuzz.py` (automated checks themselves pass).
