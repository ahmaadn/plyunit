# Input dan EventBus

`plyunit` mendukung dua pola input: **polling** langsung di dalam `fixed_update`, dan **event-driven** melalui `EventBus`.

Contoh bawaan: `uv run plyunit-example --input`, `--event-bus-input`, `--gamepad`.

Keempat service input (`Input`, `Mouse`, `Gamepad`, `Touch`) berada di `plyunit.services.input` dan di-export secara lazy dari `plyunit`. `Input` mengelola action map untuk keyboard, sedangkan `Gamepad` adalah service terpisah. Gabungkan nilainya di kode gameplay Anda.

## 1. Polling (disarankan untuk kebanyakan game)

```python
import raylib as rl
import plyunit as pu


class GameApp(pu.App):
    def on_load(self) -> None:
        self.input = pu.Input()
        self.pad = pu.Gamepad(player=0, deadzone=0.15)
        self.mouse = pu.Mouse()

        self.input.map("jump", rl.KEY_SPACE)
        self.input.map_axis(
            "move_x",
            key_neg=[rl.KEY_A, rl.KEY_LEFT],
            key_pos=[rl.KEY_D, rl.KEY_RIGHT],
        )
        self.renderer.create_pass("world")
        self.scene_manager.push(MainScene())

    def fixed_update(self, dt: float, step: int) -> None:
        if self.input.is_pressed("jump") or self.pad.is_pressed("a"):
            ...
        keyboard_x = self.input.get_axis("move_x")
        pad_x = self.pad.get_axis("left_x")
        self.move_x = pad_x if abs(pad_x) > abs(keyboard_x) else keyboard_x

        if self.mouse.is_pressed("left"):
            x, y = self.mouse.position

        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()
```

### Input (keyboard)

| Method | Fungsi |
| --- | --- |
| `Input(emit_to_bus=False)` | Action map keyboard (nama unik `@Input`) |
| `map(action, *keys)` / `unmap(action, *keys)` | Bind atau unbind key code raylib |
| `map_axis(name, key_neg=..., key_pos=...)` | Axis digital dari tombol keyboard |
| `is_pressed` / `is_down` / `is_released` | Cek status tekan, tahan, atau lepas |
| `get_axis(left, right)` / `get_axis("move_x")` | Membaca dua action atau satu axis bernama |
| `get_vector("move_x", "move_y")` | Vektor 2D ternormalisasi dari dua axis |

### Mouse

| Member | Fungsi |
| --- | --- |
| `position`, `x`, `y`, `movement` | Koordinat kursor dan perubahannya |
| `is_pressed` / `is_down` / `is_released(button)` | `"left"`, `"right"`, `"middle"`, dll. |

### Gamepad

`pu.Gamepad(player=0, deadzone=0.15)` hanya mendukung polling dan tidak mengirim event ke `EventBus`.

| Member | Fungsi |
| --- | --- |
| `is_available()` / `name_on_device` | Status koneksi dan nama controller |
| `is_pressed` / `is_down` / `is_released("a")` | Cek tombol gamepad |
| `get_axis(axis)` / `get_vector(axis_x, axis_y)` | Analog stick sesuai nilai deadzone |
| `set_vibration(left, right, duration=...)` | Menggetarkan controller |

Alias tombol: `a`, `b`, `x`, `y`, `lb`, `rb`, `lt`, `rt`, `dpad_up`, `dpad_down`, `dpad_left`, `dpad_right`, `start`, `select`, `guide`.
Nama axis: `left_x`, `left_y`, `right_x`, `right_y`, `left_trigger`, `right_trigger`.

### Touch

| Member | Fungsi |
| --- | --- |
| `count`, `position` | Jumlah sentuhan aktif dan koordinat utama |
| `is_down` / `is_pressed` / `is_released` | Status dan edge sentuhan |

Service yang terdaftar bisa diambil lewat `one("@Input")`, `one("@Mouse")`, `one("@Gamepad")`, atau `one("@Touch")`.

## 2. Jalur EventBus

`EventBus` bersifat opsional. Buat `EventBus` sebelum membuat `Input(emit_to_bus=True)` agar service input menemukan bus saat attach:

```python
class GameApp(pu.App):
    def on_load(self) -> None:
        self.bus = pu.EventBus()
        self.input = pu.Input(emit_to_bus=True)
        self.mouse = pu.Mouse()
        self.input.map("jump", rl.KEY_SPACE)

        self.bus.subscribe("key.jump.pressed", self._on_jump, priority=10)
        self.bus.subscribe("mouse.left.pressed", self._on_click)
        self.on_begin_update.connect(self._poll_input)

    def _poll_input(self, dt: float) -> None:
        self.input.update(dt)
        self.mouse.update(dt)

    def fixed_update(self, dt: float, step: int) -> None:
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def _on_jump(self, **kwargs) -> None:
        action = kwargs.get("action")
        ...

    def _on_click(self, **kwargs) -> None:
        position = kwargs.get("position")
        ...
```

### API EventBus

```python
bus.subscribe(event_name, listener, *, priority=0)
bus.unsubscribe(event_name, listener)
bus.publish(event_name, *args, **kwargs)  # kirim langsung secara sinkron
bus.defer(event_name, *args, **kwargs)    # antrekan untuk drain berikutnya
bus.dispatch()                            # dipanggil dua kali per fixed step oleh App
bus.has_listeners(event_name)
bus.clear_queue()
```

### Nama event standar

| Pola | Contoh | Sumber |
| --- | --- | --- |
| `key.{action}.pressed` / `.down` / `.released` / `.repeat` | `key.jump.pressed` | `Input` |
| `mouse.{button}.pressed` / `.down` / `.released` | `mouse.left.pressed` | `Mouse` |
| `touch.pressed` / `.down` / `.released` | `touch.pressed` | `Touch` |

Payload berisi field seperti `action`, `device`, dan `position` (untuk mouse dan touch). Event hanya diantrekan jika ada listener yang terdaftar.

## 3. Dual drain per fixed step

```text
SceneManager.begin_step()
on_begin_update(dt)             # poll Input/Mouse/Touch di sini untuk early drain
EventBus.dispatch()             # EARLY: event input siap sebelum gameplay
App.fixed_update(dt, step)
  SceneManager.update(dt)
  SceneManager.apply_pending()
on_after_update(dt)
on_end_update(dt)
on_fixed_update(dt)             # Physics, Timer, TweenAnimation
EventBus.dispatch()             # LATE: event gameplay dan collision
SceneManager.end_step()
```

- **Early drain**: mengirimkan event input yang di-poll pada `on_begin_update` sebelum `fixed_update` berjalan.
- **Late drain**: mengirimkan event yang di-defer selama gameplay atau physics.
- Gunakan `defer()` daripada `publish()` untuk event berantai agar tetap rapi mengikuti urutan frame.

## 4. Signal (`@on`)

Service dan unit bisa mendengarkan signal memakai dekorator `@on`:

```python
from plyunit import on


class MyService(pu.ServiceUnit):
    @on("@App", event="on_begin_update")
    def _poll(self, dt: float) -> None:
        ...
```

## 5. Input capture ImGui

Jika `ImGui` aktif, cek flag capture sebelum memproses input game:

```python
imgui = self.one_or_none("@ImGui", scope="global")
if imgui is not None and imgui.want_capture_keyboard():
    return
if imgui is not None and imgui.want_capture_mouse():
    return
```

Lihat [imgui.md](imgui.md).

## 6. Input one-shot saat fixed-step catch-up

Saat terjadi frame spike, `App` bisa menjalankan beberapa fixed step sekaligus dalam satu frame. Fungsi raylib seperti `IsKeyPressed` atau `IsMouseButtonPressed` tetap bernilai `True` sepanjang frame tersebut, sehingga pemanggilan langsung di `fixed_update` dapat terpicu berkali-kali.

- Edge method pada `Input`, `Mouse`, `Gamepad`, dan `Touch` (`is_pressed`, `is_released`) otomatis hanya aktif pada `App.is_first_fixed_step`.
- Query tahan tombol (`is_down`) tetap aktif di setiap substep agar pergerakan tetap halus.
- Jika memakai fungsi raylib langsung seperti `rl.IsKeyPressed(...)`, bungkus dengan cek `app.is_first_fixed_step`.

## 7. Menyimpan konfigurasi key binding

`Input` tidak membaca atau menyimpan file konfigurasi. Jika game Anda mendukung remap tombol, simpan JSON sendiri lalu daftarkan lewat `map()` / `map_axis()`:

```python
import json
from pathlib import Path

bindings = json.loads(Path("data/input.json").read_text(encoding="utf-8"))
for action, keys in bindings["actions"].items():
    self.input.map(action, *keys)
for name, axis in bindings["axes"].items():
    self.input.map_axis(name, key_neg=axis["key_neg"], key_pos=axis["key_pos"])
```
