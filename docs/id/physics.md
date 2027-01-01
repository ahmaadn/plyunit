# Fisika (Physics)

`plyunit` menyediakan satu layanan fisika 2D bawaan berbasis Rust + **Rapier2D** (`plyunit._native.physics`, dikompilasi lewat Cargo feature opsional `rapier`). Game pure-render tidak perlu mengaktifkan fisika.

Jalankan menu fisika interaktif ImGui, buka satu contoh `SceneUnit` tertentu, jalankan suite pytest, atau jalankan benchmark headless:

```bash
uv run plyunit-example --physics
uv run plyunit-example --physics shapes-gallery
uv run plyunit-example --physics --list
uv run pytest packages/plyunit/tests/integrations/physics --no-cov
uv run python benchmarks/physics_suite_benchmark.py
```

---

## 1. Mengaktifkan Fisika

Build ekstensi native (fitur `rapier` dan `imgui` sudah disertakan secara default; gunakan `--rapier` untuk membangun physics saja):

```bash
# Windows (_native.pyd) di WSL Debian:
./scripts/build_native_wsl.sh            # rapier + imgui (default)
./scripts/build_native_wsl.sh --rapier   # rapier only

# Native Linux (_native.abi3.so) di Linux/WSL:
./scripts/build_native_linux.sh          # rapier + imgui (default)
./scripts/build_native_linux.sh --rapier # rapier only
```

Lalu pasang `PhysicsConfig` di `AppConfig`:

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
            length_unit=100.0,  # piksel per meter (skala toleransi solver)
            sleep_time_threshold=0.5,  # 0.0 mematikan sleep
            idle_speed_threshold=10.0,
            iterations=4,
            damping=1.0,  # wajib dalam [0.0, 1.0]
        ),
    ),
)
```

Pada konfigurasi JSON (`AppConfig.from_file`), key yang tidak dikenal atau sudah dihapus (seperti `backend`, `world_bounds`, `spatial_hash_dim`, `spatial_hash_count`, `enable_spatial_hash`) ditolak secara ketat dengan `ValueError`.

---

## 2. Urutan Eksekusi Frame

```text
SceneManager.update(dt)        # update node, RayCast2D/ShapeCast2D, ubah transform
TransformStore.sync()
on_fixed_update -> Physics.step:
  pre_sync                     # kinematic body & area baca transform (batch Rust)
  world.step(dt)               # Rapier2D (GIL dilepas, Rayon paralel)
  post_sync                    # dynamic body tulis pose kembali & tandai child dirty
update(dt) -> render           # pakai world_transform_lerp() untuk gerakan halus
```

`Physics` otomatis terhubung ke `App.on_fixed_update`. Jangan memanggil `physics.step()` secara manual di `update()` atau `fixed_update()`.

Melepas node `PhysicsBody` / `PhysicsArea` tanpa menghancurkannya (`on_exit_tree`) melepas slot `TransformStore` dan menjeda simulasi sambil mempertahankan handle, kecepatan, bentuk, dan joint. Memasangnya kembali (`on_enter_tree`) mengikat slot baru dan melanjutkan simulasi (atau mendaftarkan ulang secara bersih bila dipindahkan ke scene dengan layanan `Physics` berbeda).

---

## 3. Body, Area, dan Geometri Statis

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

Helper gerak kinematik bergaya Godot:

```python
hit = body.move_and_collide(dx, dy)
vel = body.move_and_slide(vel, dt, up_direction=(0.0, -1.0), floor_max_angle_deg=45.0)
if body.is_on_floor():
    ...
```

### Platform satu arah (one-way)

Perilaku satu arah aktif otomatis per collider baik pada `StaticBody` maupun `KINEMATIC` `PhysicsBody` saat `is_one_way=True` (`StaticBody.user_data={"is_one_way": True}` tetap didukung). Kontak dievaluasi menggunakan normal atas lokal platform `(0, -1)` pada koordinat Y-down (sadar rotasi melalui `update_as_oneway_platform` Rapier), dan event `on_collision_enter` / `on_collision_exit` ditekan saat pass-through. `install_one_way_handler()` dipertahankan sebagai no-op idempoten untuk kompatibilitas.

### Zona sensor (`PhysicsArea`)

```python
area = pu.PhysicsArea()
area.add_shape(pu.BoxShape(width=64, height=64, friction=0.0))
area.on_body_entered.connect(on_enter)
area.on_body_exited.connect(on_exit)
node.add_component(area)
```

- `area.monitoring = False` menjeda emisi enter sambil tetap melacak overlap aktif mentah; mengubah `False -> True` langsung memancarkan enter untuk target hidup yang sedang overlap.
- `area.monitorable = False` menyembunyikan area ini dari deteksi `PhysicsArea` lain.
- Mengatur `body.enabled = False` atau `area.enabled = False` menjeda simulasi di Rapier2D dan menyembunyikannya dari `iter_body_states()`, `iter_dynamic_states()`, `iter_area_states()`, serta `PhysicsDebugDraw` (kirim `include_paused=True` atau `PhysicsDebugDraw(draw_paused=True)` bila ingin menampilkannya saat debug).
- Shape sensor pada `PhysicsBody` memancarkan `on_collision_enter` / `on_collision_exit` pada `PhysicsBody` tersebut dengan `total_impulse=0.0`.

### StaticBody (lantai dan dinding)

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

## 4. Node `RayCast2D` dan `ShapeCast2D`

Karena `NodeUnit.components` hanya menyimpan satu instance per class komponen, `RayCast2D` dan `ShapeCast2D` dibuat sebagai **subclass `NodeUnit`**. Keduanya membaca rantai transform leluhur lengkap (termasuk skala) tanpa merusak `previous_world` atau menghapus flag dirty.

```python
left_ray = pu.RayCast2D(name="LeftFloorRay", target_position=(0.0, 24.0))
left_ray.transform.set_position(-10.0, 16.0)
player.attach(left_ray)

if left_ray.is_colliding():
    hit_obj = left_ray.get_collider()
    hit_pt = left_ray.get_collision_point()  # titik permukaan akurat meski radius > 0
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

## 5. Bentuk, Combine Rule, Filter Tabrakan, Gaya, dan Joint Dasar

- **Bentuk**: `BoxShape` (`0 <= radius <= min(width, height) / 2`), `CircleShape` (`radius > 0`), `SegmentShape` (panjang non-nol, `radius >= 0`), `PolygonShape` (wajib convex sederhana; winding CW dinormalisasi ke CCW; vertex duplikat-degenerat, kolinear, concave, dan self-intersecting melempar `PhysicsValidationError`). Semua sudut dalam derajat.
- **Combine rule**: `CombineRule` (`AVERAGE` default, `MIN`, `MAX`, `MULTIPLY`, `CLAMPED_SUM`, `GEOMETRIC_MEAN`), diatur per shape lewat `friction_combine` dan `elasticity_combine`.
- **Distribusi massa**: `mass` pada body dinamis dibagi proporsional terhadap luas tiap shape padat.
- **Filter**: `CollisionFilter(layer=..., mask=..., group=...)` — bitmask 32-bit bergaya Godot (`(A.layer & B.mask) != 0 or (B.layer & A.mask) != 0`; `group` wajib di `[0, 65535]`, dan `group` non-nol yang sama tidak pernah bertabrakan). `CollisionFilter.can_collide_with()` selaras dengan Rust.
- **Validasi**: Nilai non-finite (`NaN`/`Inf`), damping di luar `[0, 1]`, `mass`/`stiffness`/dimensi non-positif, dan `group` di luar rentang melempar `PhysicsValidationError` (turunan `PhysicsError` dan `ValueError`).
- **Sinyal**: `body.on_collision_enter` (`CollisionInfo`), `body.on_collision_exit`. Penggantian shape (`sync_body_shapes` / `sync_area_shapes`) bersifat atomik.
- **Joint 2D dasar**:
  ```python
  pin = physics.add_pin_joint(body_a, body_b, anchor_a=(0.0, 0.0), anchor_b=(0.0, 0.0))
  dist = physics.add_distance_joint(
      body_a,
      body_b,
      rest_length=64.0,
      stiffness=200.0,
      damping=10.0,  # stiffness wajib > 0
  )
  physics.remove_joint(pin)
  ```
  Jika `rest_length` bernilai `None`, anchor diputar sesuai rotasi masing-masing body.

---

## 6. Query Spasial & Debug Draw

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
physics.area_query(aabb, filter=None)  # irisan shape-vs-AABB eksak
physics.query_aabb_fast(aabb)  # broad-phase AABB cepat (termasuk layer=0, mask=0)
```

`PhysicsDebugDraw` menggambar sudut membulat `BoxShape` dan menghentikan garis `ShapeCast2D` pada titik benturan lengkap dengan outline shape cast.

---

## 7. Masalah Umum

| Masalah | Solusi |
| --- | --- |
| `RuntimeError: Rust physics module plyunit._native.physics is not built` | Rebuild dengan `./scripts/build_native_wsl.sh` (Windows) atau `./scripts/build_native_linux.sh` (Linux) — keduanya sudah menyertakan `rapier` secara default |
| Simulasi terasa bergetar di koordinat piksel | Pastikan `PhysicsConfig(length_unit=100.0)` sesuai skala piksel-per-meter game Anda |
| `PhysicsValidationError` pada `PolygonShape` | Berikan vertex convex sederhana, atau susun geometri concave dari beberapa shape convex |
| `PhysicsValidationError` pada `add_distance_joint` | Isi parameter `stiffness > 0.0` yang finite secara eksplisit |
| `damping > 1.0` ditolak | Jaga `damping` dunia di `[0.0, 1.0]` (`1.0` = tanpa redaman) |
| Fisika berjalan 2x lebih cepat | Jangan panggil `physics.step()` manual di `update()` atau `fixed_update()` |
| Collider tersisa saat ganti scene | Panggil `physics.clear_statics()` atau destroy node dinamis di `on_unload()` |
