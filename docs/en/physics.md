# Physics

`plyunit` integrates `pymunk` through the optional `Physics` service. Pure-render games do not need to enable it.

Install the `physics` extra:

```bash
uv sync --package plyunit --extra physics
```

Run the bundled example: `uv run plyunit-example --physics` (`examples/example_physics.py`).

## 1. Enable Physics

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
            world_bounds=(-1000.0, -1000.0, 3000.0, 3000.0),
            spatial_hash_dim=100.0,
            spatial_hash_count=1024,
            sleep_time_threshold=0.5,
            idle_speed_threshold=0.5,
            iterations=10,
            damping=1.0,
            enable_spatial_hash=True,
        ),
    ),
)
```

When `physics.enabled` is `True`, `pu.init()` constructs `Physics` and registers it in the global service registry. `Physics` connects to `App.on_fixed_update` automatically, so do not call `Physics.step()` manually inside `update()` or `fixed_update()`.

## 2. Frame order

```text
SceneManager.update(dt)        # update nodes and mutate transforms
TransformStore.sync()
on_fixed_update -> Physics.step:
  pre_sync                     # kinematic bodies and areas read transforms
  pymunk.step
  post_sync                    # dynamic bodies write poses back to transforms
update(dt) -> render           # use world_transform_lerp() for smooth motion
```

Details: [frame-execution-order.md](frame-execution-order.md).

## 3. Body types

| Kind | API | Attached to scene tree |
| --- | --- | --- |
| Dynamic or kinematic body | `PhysicsBody` component on `NodeUnit` | Yes |
| Sensor area | `PhysicsArea` component on `NodeUnit` | Yes |
| Static world geometry | `StaticBody` via `physics.add_static` | No |

### Dynamic body

```python
body = pu.PhysicsBody(body_type=pu.BodyType.DYNAMIC, mass=1.0)
body.add_shape(pu.BoxShape(width=32, height=32, friction=0.6, elasticity=0.3))
body.filter.set_layer_bit(1, True)  # layer 1
body.filter.set_mask_bit(0, True)   # collides with layer 0

node = pu.NodeUnit(name="Box")
node.transform.set_position(100, 50)
node.add_component(body)
scene.root.attach(node)
```

`PhysicsBody` registers with `Physics` when the node enters the scene tree.

### Kinematic body

```python
body = pu.PhysicsBody(body_type=pu.BodyType.KINEMATIC)
body.add_shape(pu.BoxShape(width=120, height=16, friction=0.5))
# Move the NodeUnit transform; the engine drives velocity toward the target each step.
```

### StaticBody (floors and walls)

```python
physics: pu.Physics = scene.one("@Physics", scope="global")
physics.add_static(
    pu.StaticBody(
        position=(400.0, 560.0),
        shapes=[pu.BoxShape(width=760, height=32, friction=0.8)],
        filter=pu.CollisionFilter(layer=1, mask=0xFFFFFFFF),
    )
)
# Batch: physics.add_static_batch([...])
# Cleanup: physics.remove_static(handle) / physics.clear_statics()
```

### Sensor area

```python
area = pu.PhysicsArea()
area.add_shape(pu.BoxShape(width=64, height=64, friction=0.0))
area.on_body_entered.connect(on_enter)
area.on_body_exited.connect(on_exit)
node.add_component(area)
```

## 4. Shapes

| Class | Use |
| --- | --- |
| `BoxShape(width, height, friction, ...)` | Axis-aligned rectangle (supports `offset`, `elasticity`, `is_sensor`) |
| `CircleShape(radius, friction, ...)` | Circle |
| `SegmentShape(b, radius, friction, ...)` | Line segment / thin wall |
| `PolygonShape(vertices, ...)` | Convex polygon |

All angles in the public API are in degrees.

## 5. Collision layers

```python
LAYER_WORLD = 0
LAYER_PLAYER = 1
LAYER_ENEMY = 2

filt = pu.CollisionFilter()
filt.set_layer_bit(LAYER_PLAYER, True)  # what this body is
filt.set_mask_bit(LAYER_WORLD, True)    # what this body collides with
filt.set_mask_bit(LAYER_ENEMY, True)

body.filter = filt
```

Define your own bitmask constants in game code. `plyunit` has no built-in collision layer presets.

## 6. Forces, velocity, and collision signals

```python
body.apply_force(fx, fy)
body.apply_impulse(ix, iy)
body.velocity = (vx, vy)
body.angular_velocity = deg_per_sec
body.wake()
body.sleep()
is_asleep = body.is_sleeping
```

Collision signals on `PhysicsBody`:

```python
body.on_collision_enter.connect(handler)  # receives CollisionInfo
body.on_collision_exit.connect(handler)
```

## 7. Spatial queries

```python
physics: pu.Physics = self.one("@Physics", scope="global")
physics.point_query(x, y, max_distance=0, filter=None)
physics.ray_cast(start, end, radius=0, filter=None)
physics.area_query(aabb, filter=None)
physics.query_aabb_fast(aabb)
```

## 8. Debug draw

```python
node.add_component(
    pu.PhysicsDebugDraw(
        draw_bodies=True,
        draw_statics=True,
        draw_areas=True,
        draw_contacts=True,
    )
)
# Toggle at runtime: component.enabled = False
```

`PhysicsDebugDraw` submits to the debug pass at a high z-index.

## 9. Rendering with physics

Dynamic body poses are written back to transforms after `Physics.step()`. For smooth motion between fixed steps, use `world_transform_lerp()` when rendering:

```python
world = node.world_transform_lerp()  # interpolates using Window.alpha
```

## 10. Tilemap physics

`TileMapNode` can generate static colliders from tilemap collision layers. See [assets-tilemap-particles.md](assets-tilemap-particles.md) and [tilemap-system.md](tilemap-system.md).

## 11. Common pitfalls

| Issue | Fix |
| --- | --- |
| Bodies pass through each other | Set both `layer` and `mask` bits on `CollisionFilter` |
| Body does not register | Attach the `NodeUnit` and `PhysicsBody` to the active scene tree |
| Using an empty `NodeUnit` for walls | Use `StaticBody` with `physics.add_static(...)` |
| Double-stepping physics | Never call `physics.step()` inside `update()` or `fixed_update()` |
| Leftover colliders after scene reload | Call `physics.clear_statics()` or destroy dynamic nodes in `on_unload()` |
| Sleeping body ignores movement | Call `body.wake()` after applying an impulse or changing gravity |
