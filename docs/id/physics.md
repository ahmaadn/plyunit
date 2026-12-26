# Fisika (Physics)

`plyunit` mendukung dua backend fisika 2D yang bisa dipilih di balik kontrak `IPhysics` dan komponen yang sama:

| Backend | Class konfigurasi | Prasyarat | Cocok untuk |
| --- | --- | --- | --- |
| **Rapier** *(default)* | `pu.RapierConfig` | `./scripts/build_native_wsl.sh --rapier` | Banyak body, solver Rust paralel + SIMD, `ShapeCast2D` native, tanpa dependensi Python tambahan |
| **Pymunk** *(opsional)* | `pu.PymunkConfig` | `uv sync --package plyunit --extra physics` | Instalasi wheel Python biasa tanpa kompilasi `--rapier` di `_native.pyd` |

Game pure-render tidak perlu mengaktifkan fisika.

Jalankan contoh bawaan dengan salah satu backend:

```bash
uv run python examples/example_physics.py --backend rapier
uv run python examples/example_physics.py --backend pymunk
```

---

## 1. Mengaktifkan Fisika

### Opsi A: Rapier (`RapierConfig`, default)

Build ekstensi native dengan Cargo feature opsional `rapier` (di WSL Debian):

```bash
./scripts/build_native_wsl.sh --rapier
```

Lalu pasang `RapierConfig` di `AppConfig`:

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
            length_unit=100.0,  # piksel per meter (skala toleransi solver)
            sleep_time_threshold=0.5,
            idle_speed_threshold=10.0,
            iterations=4,
            damping=1.0,
        ),
    ),
)
```

### Opsi B: Pymunk (`PymunkConfig`)

Install extra opsional `physics`:

```bash
uv sync --package plyunit --extra physics
```

Lalu pasang `PymunkConfig`:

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

### Konfigurasi JSON (`AppConfig.from_file`)

Tambahkan `"backend": "rapier"` (default) atau `"backend": "pymunk"` di dalam objek `"physics"`.

### Build Frozen / Nuitka (`_build_lock.py`)

Untuk build statis Nuitka atau proyek terisolasi, kunci backend secara eksplisit:

```bash
uv run python scripts/lock_physics_backend.py --backend rapier   # atau pymunk
uv run python scripts/lock_physics_backend.py --clear            # kembali ke mode dev
./new_project.sh my_game --isolated --physics rapier
```

---

## 2. Urutan Eksekusi Frame

```text
SceneManager.update(dt)        # update node, RayCast2D/ShapeCast2D, ubah transform
TransformStore.sync()
on_fixed_update -> Physics.step:
  pre_sync                     # kinematic body & area baca transform (batch Rust di Rapier)
  backend.step(dt)             # Rapier (GIL dilepas, Rayon paralel) atau Pymunk
  post_sync                    # dynamic body tulis pose kembali ke transform
update(dt) -> render           # pakai world_transform_lerp() untuk gerakan halus
```

`Physics` otomatis terhubung ke `App.on_fixed_update`. Jangan memanggil `physics.step()` secara manual di `update()` atau `fixed_update()`.

---

## 3. Body, Area, dan Geometri Statis

Seluruh komponen berikut bersifat backend-agnostic dan berjalan sama persis di Rapier maupun Pymunk.

| Jenis | API | Terpasang di scene tree |
| --- | --- | --- |
| Body dinamis / kinematik | Komponen `pu.PhysicsBody` pada `NodeUnit` | Ya |
| Zona sensor / trigger | Komponen `pu.PhysicsArea` pada `NodeUnit` | Ya |
| Geometri statis | `pu.StaticBody` lewat `physics.add_static` | Tidak |
| Node raycast | `pu.RayCast2D` (subclass `NodeUnit`) | Ya (bisa pasang banyak per parent) |
| Node shape cast | `pu.ShapeCast2D` (subclass `NodeUnit`) | Ya (bisa pasang banyak per parent) |

### Body dinamis & kinematik

```python
body = pu.PhysicsBody(body_type=pu.BodyType.DYNAMIC, mass=1.0)
body.add_shape(pu.BoxShape(width=32, height=32, friction=0.6, elasticity=0.3))
node = pu.NodeUnit(name="Box")
node.transform.set_position(100, 50)
node.add_component(body)
scene.root.attach(node)
```

Helper gerak kinematik bergaya Godot (jalan di Rapier & Pymunk):

```python
hit = body.move_and_collide(dx, dy)
vel = body.move_and_slide(vel, dt, up_direction=(0.0, -1.0), floor_max_angle_deg=45.0)
if body.is_on_floor():
    ...
```

### Zona sensor (`PhysicsArea`)

```python
area = pu.PhysicsArea()
area.add_shape(pu.BoxShape(width=64, height=64, friction=0.0))
area.on_body_entered.connect(on_enter)
area.on_body_exited.connect(on_exit)
node.add_component(area)
```

### StaticBody (lantai dan dinding)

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

## 4. Node `RayCast2D` dan `ShapeCast2D`

Karena `NodeUnit.components` hanya menyimpan satu instance per class komponen, `RayCast2D` dan `ShapeCast2D` dibuat sebagai **subclass `NodeUnit`**. Anda bisa menempelkan sebanyak mungkin ray/cast ke parent node, masing-masing dengan offset dan rotasi lokal sendiri:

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

## 5. Bentuk, Filter Tabrakan, Gaya, dan Joint Dasar

- **Bentuk**: `BoxShape`, `CircleShape`, `SegmentShape`, `PolygonShape`. Semua sudut dalam derajat.
- **Filter**: `CollisionFilter(layer=..., mask=..., group=...)` — bitmask 32-bit bergaya Godot (`(A.layer & B.mask) != 0 or (B.layer & A.mask) != 0`; `group` non-nol yang sama tidak pernah bertabrakan).
- **Gaya & sleep**: `apply_force`, `apply_force_at_point`, `apply_impulse`, `apply_impulse_at_point`, `velocity`, `angular_velocity`, `wake()`, `sleep()`, `is_sleeping`.
- **Sinyal**: `body.on_collision_enter` (`CollisionInfo`), `body.on_collision_exit`.
- **Joint 2D dasar**:
  ```python
  pin = physics.add_pin_joint(body_a, body_b, anchor_a=(0.0, 0.0), anchor_b=(0.0, 0.0))
  dist = physics.add_distance_joint(
      body_a, body_b, rest_length=64.0, stiffness=200.0, damping=10.0
  )
  physics.remove_joint(pin)
  ```

---

## 6. Query Spasial & Debug Draw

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

## 7. Masalah Umum

| Masalah | Solusi |
| --- | --- |
| `RuntimeError: Rust physics module plyunit._native.physics is not built` | Rebuild di WSL dengan `./scripts/build_native_wsl.sh --rapier`, atau gunakan `PymunkConfig` |
| Simulasi Rapier terasa bergetar di koordinat piksel | Pastikan `RapierConfig(length_unit=100.0)` sesuai skala piksel-per-meter game Anda |
| Body saling menembus | Set bit `layer` dan `mask` pada `CollisionFilter` |
| Fisika berjalan 2x lebih cepat | Jangan panggil `physics.step()` manual di `update()` atau `fixed_update()` |
| Collider tersisa saat ganti scene | Panggil `physics.clear_statics()` atau destroy node dinamis di `on_unload()` |
