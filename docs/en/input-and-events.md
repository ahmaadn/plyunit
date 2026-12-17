# Input and EventBus

`plyunit` supports two input patterns: direct **polling** inside `fixed_update`, and **event-driven** input via `EventBus`.

Examples: `uv run plyunit-example --input`, `--event-bus-input`, `--gamepad`.

The four device services (`Input`, `Mouse`, `Gamepad`, `Touch`) live in `plyunit.services.input` and are lazily exported from `plyunit`. `Input` handles keyboard action maps, while `Gamepad` is a separate device service. Combine their values in your gameplay code.

## 1. Polling (recommended for most games)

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

| Method | Meaning |
| --- | --- |
| `Input(emit_to_bus=False)` | Keyboard action map (unique name `@Input`) |
| `map(action, *keys)` / `unmap(action, *keys)` | Bind or unbind raylib key codes |
| `map_axis(name, key_neg=..., key_pos=...)` | Digital keyboard axis |
| `is_pressed` / `is_down` / `is_released` | Edge and level queries |
| `get_axis(left, right)` / `get_axis("move_x")` | Read two actions or a named axis |
| `get_vector("move_x", "move_y")` | Normalized 2D vector from two named axes |

### Mouse

| Member | Meaning |
| --- | --- |
| `position`, `x`, `y`, `movement` | Cursor coordinates and delta |
| `is_pressed` / `is_down` / `is_released(button)` | `"left"`, `"right"`, `"middle"`, etc. |

### Gamepad

`pu.Gamepad(player=0, deadzone=0.15)` is poll-only and does not emit `EventBus` events.

| Member | Meaning |
| --- | --- |
| `is_available()` / `name_on_device` | Connection status and device name |
| `is_pressed` / `is_down` / `is_released("a")` | Button queries |
| `get_axis(axis)` / `get_vector(axis_x, axis_y)` | Analog axes using the configured deadzone |
| `set_vibration(left, right, duration=...)` | Best-effort controller rumble |

Button aliases: `a`, `b`, `x`, `y`, `lb`, `rb`, `lt`, `rt`, `dpad_up`, `dpad_down`, `dpad_left`, `dpad_right`, `start`, `select`, `guide`.
Axis names: `left_x`, `left_y`, `right_x`, `right_y`, `left_trigger`, `right_trigger`.

### Touch

| Member | Meaning |
| --- | --- |
| `count`, `position` | Active touch count and primary coordinates |
| `is_down` / `is_pressed` / `is_released` | Touch state and edge queries |

Query registered services with `one("@Input")`, `one("@Mouse")`, `one("@Gamepad")`, or `one("@Touch")`.

## 2. EventBus path

`EventBus` is opt-in. Construct `EventBus` before creating `Input(emit_to_bus=True)` so the input service finds the bus on attach:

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

### EventBus API

```python
bus.subscribe(event_name, listener, *, priority=0)
bus.unsubscribe(event_name, listener)
bus.publish(event_name, *args, **kwargs)  # immediate synchronous dispatch
bus.defer(event_name, *args, **kwargs)    # queued for the next drain
bus.dispatch()                            # called twice per fixed step by App
bus.has_listeners(event_name)
bus.clear_queue()
```

### Standard event names

| Pattern | Example | Source |
| --- | --- | --- |
| `key.{action}.pressed` / `.down` / `.released` / `.repeat` | `key.jump.pressed` | `Input` |
| `mouse.{button}.pressed` / `.down` / `.released` | `mouse.left.pressed` | `Mouse` |
| `touch.pressed` / `.down` / `.released` | `touch.pressed` | `Touch` |

Payloads include fields such as `action`, `device`, and `position` (for mouse and touch). Events are only queued when at least one listener is subscribed.

## 3. Dual drain per fixed step

```text
SceneManager.begin_step()
on_begin_update(dt)             # poll Input/Mouse/Touch here for early drain
EventBus.dispatch()             # EARLY: input events ready before gameplay
App.fixed_update(dt, step)
  SceneManager.update(dt)
  SceneManager.apply_pending()
on_after_update(dt)
on_end_update(dt)
on_fixed_update(dt)             # Physics, Timer, TweenAnimation
EventBus.dispatch()             # LATE: gameplay and collision events
SceneManager.end_step()
```

- **Early drain**: delivers input events polled in `on_begin_update` before `fixed_update` runs.
- **Late drain**: delivers events deferred during gameplay or physics.
- Prefer `defer()` over `publish()` for chained gameplay events so execution stays aligned with frame order.

## 4. Signals (`@on`)

Services and units can bind to signals using `@on`:

```python
from plyunit import on


class MyService(pu.ServiceUnit):
    @on("@App", event="on_begin_update")
    def _poll(self, dt: float) -> None:
        ...
```

## 5. ImGui input capture

When `ImGui` is enabled, check capture flags before handling game input:

```python
imgui = self.one_or_none("@ImGui", scope="global")
if imgui is not None and imgui.want_capture_keyboard():
    return
if imgui is not None and imgui.want_capture_mouse():
    return
```

See [imgui.md](imgui.md).

## 6. One-shot input under fixed-step catch-up

During frame spikes, `App` may run multiple fixed steps in one wall-clock frame. Raylib's `IsKeyPressed` / `IsMouseButtonPressed` stay true for the entire frame, which would cause raw raylib calls inside `fixed_update` to fire multiple times.

- `Input`, `Mouse`, `Gamepad`, and `Touch` edge methods (`is_pressed`, `is_released`) automatically fire only on `App.is_first_fixed_step`.
- Level queries (`is_down`) remain active on every substep for smooth movement.
- If you call raw `rl.IsKeyPressed(...)`, guard it with `app.is_first_fixed_step`.

## 7. Application-owned binding files

`Input` does not load or save binding files. If your game supports remappable keys, store your own JSON and bind keys with `map()` / `map_axis()`:

```python
import json
from pathlib import Path

bindings = json.loads(Path("data/input.json").read_text(encoding="utf-8"))
for action, keys in bindings["actions"].items():
    self.input.map(action, *keys)
for name, axis in bindings["axes"].items():
    self.input.map_axis(name, key_neg=axis["key_neg"], key_pos=axis["key_pos"])
```
