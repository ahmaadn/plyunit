# Physics

`plyunit` mengintegrasikan `pymunk` melalui service opsional `Physics`. Game yang hanya melakukan rendering tidak perlu mengaktifkannya.

Pasang extra `physics`:

```bash
uv sync --package plyunit --extra physics
```

Jalankan example bawaan: `uv run plyunit-example --physics` (`examples/example_physics.py`).

## 1. Mengaktifkan Physics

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

Saat `physics.enabled` bernilai `True`, `pu.init()` membuat `Physics` dan mendaftarkannya ke service registry global. `Physics` otomatis terhubung ke `App.on_fixed_update`, jadi jangan memanggil `Physics.step()` secara manual di `update()` atau `fixed_update()`.

## 2. Urutan frame

```text
SceneManager.update(dt)        # update node dan ubah transform
TransformStore.sync()
on_fixed_update -> Physics.step:
  pre_sync                     # kinematic body dan area membaca transform
  pymunk.step
  post_sync                    # dynamic body menulis posisi balik ke transform
update(dt) -> render           # pakai world_transform_lerp() untuk gerakan halus
```

Detail: [frame-execution-order.md](frame-execution-order.md).

## 3. Jenis body

| Jenis | API | Masuk scene tree |
| --- | --- | --- |
| Dynamic atau kinematic body | Component `PhysicsBody` di `NodeUnit` | Ya |
| Sensor area | Component `PhysicsArea` di `NodeUnit` | Ya |
| Geometri statis | `StaticBody` lewat `physics.add_static` | Tidak |

### Dynamic body

```python
body = pu.PhysicsBody(body_type=pu.BodyType.DYNAMIC, mass=1.0)
body.add_shape(pu.BoxShape(width=32, height=32, friction=0.6, elasticity=0.3))
body.filter.set_layer_bit(1, True)  # berada di layer 1
body.filter.set_mask_bit(0, True)   # bertabrakan dengan layer 0

node = pu.NodeUnit(name="Box")
node.transform.set_position(100, 50)
node.add_component(body)
scene.root.attach(node)
```

`PhysicsBody` terdaftar ke `Physics` saat node masuk ke scene tree.

### Kinematic body

```python
body = pu.PhysicsBody(body_type=pu.BodyType.KINEMATIC)
body.add_shape(pu.BoxShape(width=120, height=16, friction=0.5))
# Gerakkan transform NodeUnit; engine menghitung velocity menuju target tiap step.
```

### StaticBody (lantai dan dinding)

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
# Hapus: physics.remove_static(handle) / physics.clear_statics()
```

### Sensor area

```python
area = pu.PhysicsArea()
area.add_shape(pu.BoxShape(width=64, height=64, friction=0.0))
area.on_body_entered.connect(on_enter)
area.on_body_exited.connect(on_exit)
node.add_component(area)
```

## 4. Shape

| Class | Kegunaan |
| --- | --- |
| `BoxShape(width, height, friction, ...)` | Kotak axis-aligned (mendukung `offset`, `elasticity`, `is_sensor`) |
| `CircleShape(radius, friction, ...)` | Lingkaran |
| `SegmentShape(b, radius, friction, ...)` | Garis / dinding tipis |
| `PolygonShape(vertices, ...)` | Poligon cembung (convex) |

Semua sudut pada public API memakai satuan derajat (degrees).

## 5. Collision layer

```python
LAYER_WORLD = 0
LAYER_PLAYER = 1
LAYER_ENEMY = 2

filt = pu.CollisionFilter()
filt.set_layer_bit(LAYER_PLAYER, True)  # identitas layer body ini
filt.set_mask_bit(LAYER_WORLD, True)    # layer yang bisa ditabrak
filt.set_mask_bit(LAYER_ENEMY, True)

body.filter = filt
```

Definisikan konstanta bitmask Anda sendiri di kode game. `plyunit` tidak menyediakan preset collision layer bawaan.

## 6. Force, velocity, dan collision signal

```python
body.apply_force(fx, fy)
body.apply_impulse(ix, iy)
body.velocity = (vx, vy)
body.angular_velocity = deg_per_sec
body.wake()
body.sleep()
is_asleep = body.is_sleeping
```

Collision signal pada `PhysicsBody`:

```python
body.on_collision_enter.connect(handler)  # menerima CollisionInfo
body.on_collision_exit.connect(handler)
```

## 7. Spatial query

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
# Matikan saat runtime: component.enabled = False
```

`PhysicsDebugDraw` menggambar ke debug pass dengan z-index tinggi.

## 9. Rendering dengan physics

Posisi dynamic body ditulis kembali ke transform setelah `Physics.step()`. Agar gerakan terlihat halus di antara fixed step, gunakan `world_transform_lerp()` saat rendering:

```python
world = node.world_transform_lerp()  # interpolasi memakai Window.alpha
```

## 10. Tilemap physics

`TileMapNode` bisa membuat static collider otomatis dari layer collision tilemap. Lihat [assets-tilemap-particles.md](assets-tilemap-particles.md) dan [tilemap-system.md](tilemap-system.md).

## 11. Masalah umum

| Masalah | Solusi |
| --- | --- |
| Body saling tembus | Pastikan `layer` dan `mask` bit sudah diatur di `CollisionFilter` |
| Body tidak terdaftar | Pastikan `NodeUnit` dan `PhysicsBody` sudah di-attach ke scene tree aktif |
| Memakai `NodeUnit` kosong untuk dinding | Gunakan `StaticBody` lewat `physics.add_static(...)` |
| Double-stepping physics | Jangan memanggil `physics.step()` di dalam `update()` atau `fixed_update()` |
| Sisa collider setelah reload scene | Panggil `physics.clear_statics()` atau hapus dynamic node di `on_unload()` |
| Body tertidur tidak mau bergerak | Panggil `body.wake()` setelah memberi impulse atau mengubah gravity |
