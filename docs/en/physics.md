# Physics

`plyunit` supports two switchable 2D physics backends behind the same `IPhysics` port and shared components:

| Backend | Config class | Prerequisite | Best for |
| --- | --- | --- | --- |
| **Rapier** *(default)* | `pu.RapierConfig` | `./scripts/build_native_wsl.sh --rapier` | High body counts, parallel + SIMD Rust solver, native swept `ShapeCast2D`, zero extra Python deps |
| **Pymunk** *(optional)* | `pu.PymunkConfig` | `uv sync --package plyunit --extra physics` | Pure-Python wheel install without rebuilding `_native.pyd` with `--rapier` |

Pure-render games do not need to enable physics.

Run the bundled example with either backend:

```bash
uv run python examples/example_physics.py --backend rapier
uv run python examples/example_physics.py --backend pymunk
```

---

## 1. Enable Physics

### Option A: Rapier (`RapierConfig`, default)

Build the native extension with the optional `rapier` Cargo feature (in WSL Debian):

```bash
./scripts/build_native_wsl.sh --rapier
```

Then configure `RapierConfig` in `AppConfig`:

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
        physics=pu.RapierConfig(
            enabled=True,
            gravity=(0.0, 900.0),
            length_unit=100.0,  # pixels per meter (scales solver tolerances)
            sleep_time_threshold=0.5,
            idle_speed_threshold=10.0,
            iterations=4,
            damping=1.0,
        ),
    ),
)
```

### Option B: Pymunk (`PymunkConfig`)

Install the optional `physics` extra:

```bash
uv sync --package plyunit --extra physics
```

Then configure `PymunkConfig`:

```python
physics = pu.PymunkConfig(
    enabled=True,
    gravity=(0.0, 900.0),
    world_bounds=(-1000.0, -1000.0, 3000.0, 3000.0),
    spatial_hash_dim=100.0,
    spatial_hash_count=1024,
    sleep_time_threshold=0.5,
    idle_speed_threshold=10.0,
    iterations=10,
    damping=1.0,
    enable_spatial_hash=True,
)
```

### JSON config (`AppConfig.from_file`)

Specify `"backend": "rapier"` (default) or `"backend": "pymunk"` inside the `"physics"` object.

### Frozen / Nuitka builds (`_build_lock.py`)

For static Nuitka builds or isolated projects, lock the active backend explicitly:

```bash
uv run python scripts/lock_physics_backend.py --backend rapier   # or pymunk
uv run python scripts/lock_physics_backend.py --clear            # return to dev mode
./new_project.sh my_game --isolated --physics rapier
```

---

## 2. Frame order

```text
SceneManager.update(dt)        # update nodes, RayCast2D/ShapeCast2D, mutate transforms
TransformStore.sync()
on_fixed_update -> Physics.step:
  pre_sync                     # kinematic bodies & areas sync from transforms (Rust batch on Rapier)
  backend.step(dt)             # Rapier (GIL released, Rayon parallel) or Pymunk
  post_sync                    # dynamic bodies write poses back to transforms
update(dt) -> render           # use world_transform_lerp() for smooth motion
```

`Physics` subscribes to `App.on_fixed_update` automatically. Never call `physics.step()` manually inside `update()` or `fixed_update()`.

---

## 3. Bodies, Areas, and Static Geometry

All components below are backend-agnostic and work identically on Rapier and Pymunk.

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
body.add_shape(pu.BoxShape(width=32, height=32, friction=0.6, elasticity=0.3))
node = pu.NodeUnit(name="Box")
node.transform.set_position(100, 50)
node.add_component(body)
scene.root.attach(node)
```

Kinematic movement helpers (Godot-style, works on both Rapier and Pymunk):

```python
hit = body.move_and_collide(dx, dy)
vel = body.move_and_slide(vel, dt, up_direction=(0.0, -1.0), floor_max_angle_deg=45.0)
if body.is_on_floor():
    ...
```

### Sensor area (`PhysicsArea`)

```python
area = pu.PhysicsArea()
area.add_shape(pu.BoxShape(width=64, height=64, friction=0.0))
area.on_body_entered.connect(on_enter)
area.on_body_exited.connect(on_exit)
node.add_component(area)
```

### StaticBody (floors and walls)

```python
physics: pu.IPhysics = scene.one("@Physics", scope="global")
physics.add_static(
    pu.StaticBody(
        position=(400.0, 560.0),
        shapes=[pu.BoxShape(width=760, height=32, friction=0.8)],
        filter=pu.CollisionFilter(layer=1, mask=0xFFFFFFFF),
    )
)
```

---

## 4. `RayCast2D` and `ShapeCast2D` Nodes

Because `NodeUnit.components` allows one instance per component class, `RayCast2D` and `ShapeCast2D` are **`NodeUnit` subclasses**. Attach as many as you need to a parent node, each with its own local offset and rotation:

```python
left_ray = pu.RayCast2D(name="LeftFloorRay", target_position=(0.0, 24.0))
left_ray.transform.set_position(-10.0, 16.0)
player.attach(left_ray)

right_ray = pu.RayCast2D(name="RightFloorRay", target_position=(0.0, 24.0))
right_ray.transform.set_position(10.0, 16.0)
player.attach(right_ray)

if left_ray.is_colliding():
    hit_obj = left_ray.get_collider()
    hit_pt = left_ray.get_collision_point()
    hit_normal = left_ray.get_collision_normal()
```

```python
ground_cast = pu.ShapeCast2D(
    shape=pu.BoxShape(width=24.0, height=6.0, friction=0.0),
    target_position=(0.0, 18.0),
)
player.attach(ground_cast)
if ground_cast.is_colliding():
    collider = ground_cast.get_collider(0)
```

---

## 5. Shapes, Collision Filters, Forces, and Basic Joints

- **Shapes**: `BoxShape`, `CircleShape`, `SegmentShape`, `PolygonShape`. All angles are in degrees.
- **Filters**: `CollisionFilter(layer=..., mask=..., group=...)` — Godot-style 32-bit bitmasks (`(A.layer & B.mask) != 0 or (B.layer & A.mask) != 0`; same non-zero `group` never collides).
- **Forces & sleep**: `apply_force`, `apply_force_at_point`, `apply_impulse`, `apply_impulse_at_point`, `velocity`, `angular_velocity`, `wake()`, `sleep()`, `is_sleeping`.
- **Signals**: `body.on_collision_enter` (`CollisionInfo`), `body.on_collision_exit`.
- **Basic 2D joints**:
  ```python
  pin = physics.add_pin_joint(body_a, body_b, anchor_a=(0.0, 0.0), anchor_b=(0.0, 0.0))
  dist = physics.add_distance_joint(
      body_a, body_b, rest_length=64.0, stiffness=200.0, damping=10.0
  )
  physics.remove_joint(pin)
  ```

---

## 6. Spatial Queries & Debug Draw

```python
physics: pu.IPhysics = self.one("@Physics", scope="global")
physics.point_query(x, y, max_distance=0.0, filter=None)
physics.ray_cast(start, end, radius=0.0, filter=None)
physics.shape_cast(shape, start, end, rotation=0.0, filter=None)
physics.area_query(aabb, filter=None)
physics.query_aabb_fast(aabb)
```

```python
node.add_component(
    pu.PhysicsDebugDraw(
        draw_bodies=True,
        draw_statics=True,
        draw_areas=True,
        draw_contacts=True,
        draw_raycasts=True,
    )
)
```

---

## 7. Common pitfalls

| Issue | Fix |
| --- | --- |
| `RuntimeError: Rust physics module plyunit._native.physics is not built` | Rebuild in WSL with `./scripts/build_native_wsl.sh --rapier`, or use `PymunkConfig` |
| Rapier jitter or sluggish sleep in pixel coordinates | Set `RapierConfig(length_unit=100.0)` matching your game's pixels-per-meter scale |
| Bodies pass through each other | Set both `layer` and `mask` bits on `CollisionFilter` |
| Double-stepping physics | Never call `physics.step()` inside `update()` or `fixed_update()` |
| Leftover colliders after scene reload | Call `physics.clear_statics()` or destroy dynamic nodes in `on_unload()` |
