# Physics

`plyunit` ships a single built-in 2D physics service powered by Rust + **Rapier2D** (`plyunit._native.physics`, compiled via the optional `rapier` Cargo feature). Pure-render games do not need to enable physics.

Run the interactive ImGui physics menu, launch a specific `SceneUnit` example, run the pytest suite, or execute the headless benchmark:

```bash
uv run plyunit-example --physics
uv run plyunit-example --physics shapes-gallery
uv run plyunit-example --physics --list
uv run pytest packages/plyunit/tests/integrations/physics --no-cov
uv run python benchmarks/physics_suite_benchmark.py
```

---

## 1. Enable Physics

Build the native extension (both `rapier` and `imgui` are included by default; pass `--rapier` to build only physics):

```bash
# Windows (_native.pyd) in WSL Debian:
./scripts/build_native_wsl.sh            # rapier + imgui (default)
./scripts/build_native_wsl.sh --rapier   # rapier only

# Native Linux (_native.abi3.so) in Linux/WSL:
./scripts/build_native_linux.sh          # rapier + imgui (default)
./scripts/build_native_linux.sh --rapier # rapier only
```

Then configure `PhysicsConfig` in `AppConfig`:

```python
app = pu.init(
    MyApp(),
    pu.AppConfig(
        title="Physics Demo",
        window_width=1280,
        window_height=720,
        assets_path="./data",
        target_fps=60,
        fixed_update_hz=60,
        max_frame_delta_time=0.25,
        max_substeps_per_frame=5,
        log_level="INFO",
        graphics=pu.GraphicsConfig(
            display_mode="windowed",
            scale_mode="letterbox",
            vsync=True,
            resizable=True,
            letterbox_color=(0, 0, 0, 255),
            map_mouse=True,
        ),
        physics=pu.PhysicsConfig(
            enabled=True,
            gravity=(0.0, 900.0),
            length_unit=100.0,  # pixels per meter (scales solver tolerances)
            sleep_time_threshold=0.5,  # 0.0 disables sleeping
            idle_speed_threshold=10.0,
            iterations=4,
            damping=1.0,  # must be in [0.0, 1.0]
        ),
    ),
)
```

In JSON configs (`AppConfig.from_file`), unknown or removed keys (such as legacy `backend`, `world_bounds`, `spatial_hash_dim`, `spatial_hash_count`, `enable_spatial_hash`) are rejected strictly with `ValueError`.

---

## 2. Frame order

```text
SceneManager.update(dt)        # update nodes, RayCast2D/ShapeCast2D, mutate transforms
TransformStore.sync()
on_fixed_update -> Physics.step:
  pre_sync                     # kinematic bodies & areas sync from transforms (Rust batch)
  world.step(dt)               # Rapier2D (GIL released, Rayon parallel)
  post_sync                    # dynamic bodies write poses back & dirty child nodes
update(dt) -> render           # use world_transform_lerp() for smooth motion
```

`Physics` subscribes to `App.on_fixed_update` automatically. Never call `physics.step()` manually inside `update()` or `fixed_update()`.

Detaching a `PhysicsBody` / `PhysicsArea` node without destroying it (`on_exit_tree`) unbinds its `TransformStore` slot and pauses simulation while keeping its handle, velocity, shapes, and joints intact. Reattaching (`on_enter_tree`) rebinds a new slot and resumes simulation (or re-registers cleanly when moved to a scene with a different `Physics` service).

---

## 3. Bodies, Areas, and Static Geometry

| Kind | API | Attached to scene tree |
| --- | --- | --- |
| Dynamic or kinematic body | `pu.PhysicsBody` component on `NodeUnit` | Yes |
| Sensor / trigger zone | `pu.PhysicsArea` component on `NodeUnit` | Yes |
| Static world geometry | `pu.StaticBody` via `physics.add_static` | No |
| Ray query node | `pu.RayCast2D` (`NodeUnit` subclass) | Yes (attach multiple per parent) |
| Swept shape query node | `pu.ShapeCast2D` (`NodeUnit` subclass) | Yes (attach multiple per parent) |

### Dynamic & kinematic bodies

```python
body = pu.PhysicsBody(body_type=pu.BodyType.DYNAMIC, mass=1.0)
body.add_shape(
    pu.BoxShape(
        width=32,
        height=32,
        friction=0.6,
        elasticity=0.3,
        friction_combine=pu.CombineRule.AVERAGE,
        elasticity_combine=pu.CombineRule.AVERAGE,
    )
)
node = pu.NodeUnit(name="Box")
node.transform.set_position(100, 50)
node.add_component(body)
scene.root.attach(node)
```

Kinematic movement helpers (Godot-style):

```python
hit = body.move_and_collide(dx, dy)
vel = body.move_and_slide(vel, dt, up_direction=(0.0, -1.0), floor_max_angle_deg=45.0)
if body.is_on_floor():
    ...
```

### One-way platforms

One-way behavior is auto-active per collider on both `StaticBody` and `KINEMATIC` `PhysicsBody` whenever `is_one_way=True` (legacy `StaticBody.user_data={"is_one_way": True}` is also honored). Contacts are evaluated in the platform's local Y-down up normal `(0, -1)` (rotation-aware via Rapier's `update_as_oneway_platform`), and pass-through contacts suppress `on_collision_enter` / `on_collision_exit`. `install_one_way_handler()` remains as an idempotent no-op for compatibility.

### Sensor area (`PhysicsArea`)

```python
area = pu.PhysicsArea()
area.add_shape(pu.BoxShape(width=64, height=64, friction=0.0))
area.on_body_entered.connect(on_enter)
area.on_body_exited.connect(on_exit)
node.add_component(area)
```

- `area.monitoring = False` pauses enter emission while retaining raw active overlaps; toggling `False -> True` immediately emits enter events for currently overlapping live targets.
- `area.monitorable = False` hides this area from detection by other `PhysicsArea`s.
- Setting `body.enabled = False` or `area.enabled = False` pauses simulation in Rapier2D and hides it from `iter_body_states()`, `iter_dynamic_states()`, `iter_area_states()`, and `PhysicsDebugDraw` (pass `include_paused=True` or `PhysicsDebugDraw(draw_paused=True)` to inspect paused bodies/areas).
- Sensor shapes on a `PhysicsBody` emit `on_collision_enter` / `on_collision_exit` on that `PhysicsBody` with `total_impulse=0.0`.

### StaticBody (floors and walls)

```python
physics: pu.Physics = scene.one("@Physics", scope="global")
physics.add_static(
    pu.StaticBody(
        position=(400.0, 560.0),
        shapes=[pu.BoxShape(width=760, height=32, friction=0.8)],
        filter=pu.CollisionFilter(layer=1, mask=0xFFFFFFFF),
        is_one_way=False,
    )
)
```

---

## 4. `RayCast2D` and `ShapeCast2D` Nodes

Because `NodeUnit.components` allows one instance per component class, `RayCast2D` and `ShapeCast2D` are **`NodeUnit` subclasses**. Both read the full ancestor transform chain (including scale) without mutating `previous_world` or clearing dirty flags.

```python
left_ray = pu.RayCast2D(name="LeftFloorRay", target_position=(0.0, 24.0))
left_ray.transform.set_position(-10.0, 16.0)
player.attach(left_ray)

if left_ray.is_colliding():
    hit_obj = left_ray.get_collider()
    hit_pt = (
        left_ray.get_collision_point()
    )  # exact surface witness point even when radius > 0
    hit_normal = left_ray.get_collision_normal()
```

```python
ground_cast = pu.ShapeCast2D(
    shape=pu.BoxShape(width=24.0, height=6.0, radius=4.0, friction=0.0),
    target_position=(0.0, 18.0),
)
player.attach(ground_cast)
```

---

## 5. Shapes, Combine Rules, Collision Filters, Forces, and Basic Joints

- **Shapes**: `BoxShape` (`0 <= radius <= min(width, height) / 2`), `CircleShape` (`radius > 0`), `SegmentShape` (non-zero length, `radius >= 0`), `PolygonShape` (simple convex only; CW winding is normalized to CCW; duplicate-degenerate, collinear, concave, and self-intersecting vertices raise `PhysicsValidationError`). All angles are in degrees.
- **Combine rules**: `CombineRule` (`AVERAGE` default, `MIN`, `MAX`, `MULTIPLY`, `CLAMPED_SUM`, `GEOMETRIC_MEAN`), configured per shape via `friction_combine` and `elasticity_combine`.
- **Mass distribution**: Dynamic body `mass` is distributed proportionally by area across solid shapes.
- **Filters**: `CollisionFilter(layer=..., mask=..., group=...)` — Godot-style 32-bit bitmasks (`(A.layer & B.mask) != 0 or (B.layer & A.mask) != 0`; `group` must be in `[0, 65535]`, and matching non-zero `group` never collides). `CollisionFilter.can_collide_with()` matches Rust exactly.
- **Validation**: Non-finite values (`NaN`/`Inf`), out-of-range damping (`not in [0, 1]`), non-positive `mass`/`stiffness`/dimensions, and invalid `group` raise `PhysicsValidationError` (a subclass of both `PhysicsError` and `ValueError`).
- **Signals**: `body.on_collision_enter` (`CollisionInfo`), `body.on_collision_exit`. Shape replacement (`sync_body_shapes` / `sync_area_shapes`) is atomic.
- **Basic 2D joints**:
  ```python
  pin = physics.add_pin_joint(body_a, body_b, anchor_a=(0.0, 0.0), anchor_b=(0.0, 0.0))
  dist = physics.add_distance_joint(
      body_a,
      body_b,
      rest_length=64.0,
      stiffness=200.0,
      damping=10.0,  # stiffness must be > 0
  )
  physics.remove_joint(pin)
  ```
  When `rest_length` is `None`, anchors are rotated by each body's current angle.

---

## 6. Spatial Queries & Debug Draw

```python
physics: pu.Physics = self.one("@Physics", scope="global")
physics.point_query(x, y, max_distance=0.0, filter=None)
physics.ray_cast(start, end, radius=0.0, filter=None, exclude_one_way=False)
physics.ray_cast_detailed(start, end, radius=0.0, filter=None, exclude_one_way=False)
physics.shape_cast(
    shape,
    start,
    end,
    rotation=0.0,
    filter=None,
    stop_at_penetration=True,
    exclude_one_way=False,
    exclude_sensors=False,
)
physics.area_query(aabb, filter=None)  # exact shape-vs-AABB intersection
physics.query_aabb_fast(aabb)  # fast broad-phase AABB (includes layer=0, mask=0)
```

`PhysicsDebugDraw` renders rounded `BoxShape` corners and stops `ShapeCast2D` lines at the hit pose with the cast shape outline.

---

## 7. Common pitfalls

| Issue | Fix |
| --- | --- |
| `RuntimeError: Rust physics module plyunit._native.physics is not built` | Rebuild with `./scripts/build_native_wsl.sh` (Windows) or `./scripts/build_native_linux.sh` (Linux) — both include `rapier` by default |
| Jitter or sluggish sleep in pixel coordinates | Set `PhysicsConfig(length_unit=100.0)` matching your game's pixels-per-meter scale |
| `PhysicsValidationError` on `PolygonShape` | Supply simple convex vertices, or compose concave geometry from multiple convex shapes |
| `PhysicsValidationError` on `add_distance_joint` | Provide explicit finite `stiffness > 0.0` |
| `damping > 1.0` rejected | Keep world `damping` in `[0.0, 1.0]` (`1.0` = no damping) |
| Double-stepping physics | Never call `physics.step()` inside `update()` or `fixed_update()` |
| Leftover colliders after scene reload | Call `physics.clear_statics()` or destroy dynamic nodes in `on_unload()` |
