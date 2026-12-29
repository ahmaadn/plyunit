# Input and EventBus

`plyunit` supports two input patterns: direct **polling** inside `fixed_update`, and **event-driven** input via `EventBus`.

Examples: `uv run plyunit-example --input`, `--event-bus-input`, `--gamepad`.

The four device services (`Input`, `Mouse`, `Gamepad`, `Touch`) live in `plyunit.services.input` and are lazily exported from `plyunit`. `Input` handles keyboard action maps, while `Gamepad` is a separate device service. Combine their values in your gameplay code.

## 1. Polling (recommended for most games)

```python
import plyunit as pu


class GameApp(pu.App):
    def on_load(self) -> None:
        self.input = pu.Input()
        self.pad = pu.Gamepad(player=0, deadzone=0.15)
        self.mouse = pu.Mouse()

        self.input.bind("jump", pu.KeyBinding.KEY_SPACE)
        self.input.bind(
            "select_all",
            pu.KeyBinding.KEY_A.with_mods(ctrl=True),
        )
        self.input.bind_axis(
            "move_x",
            negative=(pu.KeyBinding.KEY_A, pu.KeyBinding.KEY_LEFT),
            positive=(pu.KeyBinding.KEY_D, pu.KeyBinding.KEY_RIGHT),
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

### Input (unified action map)

| Method | Meaning |
| --- | --- |
| `Input(emit_to_bus=False)` | Cross-device action map (unique name `@Input`) |
| `bind(action, *bindings)` / `unbind(action, *bindings)` | Bind or unbind `InputBinding` entries (`KeyBinding.KEY_*`, mouse, gamepad, touch) |
| `rebind(action, old, new)` / `clear_action(action)` | Replace a single binding or remove all bindings for an action |
| `get_bindings(action)` | Return the tuple of registered bindings for an action |
| `bind_axis(name, negative=..., positive=...)` | Named 1D axis from sequences of `InputBinding` entries |
| `is_pressed` / `is_pressed_repeat` / `is_down` / `is_released` / `is_up` | Edge and level queries |
| `get_axis(left, right)` / `get_axis("move_x")` | Read two actions or a named axis |
| `get_vector("move_x", "move_y")` | Normalized 2D vector from two named axes |
| `to_dict()` / `load_dict(data, replace=True)` | Serialize and restore bindings as compact JSON-friendly dicts |

#### `KeyBinding` and modifier combos

- Use pre-built constants (`pu.KeyBinding.KEY_A`, `pu.KeyBinding.KEY_SPACE`, `pu.KeyBinding.KEY_LEFT_CONTROL`) or construct directly (`pu.KeyBinding(rl.KEY_A)`).
- Specify modifier combinations explicitly via constructor flags or `.with_mods(...)`:
  - Side-specific flags: `left_ctrl`, `right_ctrl`, `left_shift`, `right_shift`, `left_alt`, `right_alt`, `left_super`, `right_super`.
  - Generic aliases (left OR right): `ctrl`, `shift`, `alt`, `super`.
- **Strict matching:** active modifiers must match the binding. For example, `Shift+W` does not match `KeyBinding.KEY_W`.
- Binding a modifier key itself (e.g., `KeyBinding.KEY_LEFT_SHIFT`) ignores that key's own modifier flag so holding Left Shift alone matches while `Left Ctrl + Left Shift` does not.
- `.with_mods(...)` replaces all modifier flags in one call (omitted flags default to `False`).

#### `MouseButtonBinding`

- Use pre-built constants (`pu.MouseButtonBinding.left`, `.right`, `.middle`, `.side`, `.extra`, `.forward`, `.back`) or construct directly (`pu.MouseButtonBinding("left")`).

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
        self.mouse = pu.Mouse(emit_to_bus=True)
        self.input.bind("jump", pu.KeyBinding.KEY_SPACE)

        self.bus.subscribe("action.jump.pressed", self._on_jump, priority=10)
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
| `action.{action}.pressed` / `.down` / `.released` / `.repeat` | `action.jump.pressed` | `Input` |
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
    def _poll(self, dt: float) -> None: ...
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

`Input` does not read or write files on disk. If your game supports remappable bindings, serialize with `to_dict()` and restore with `load_dict()`:

```python
import json
from pathlib import Path

Path("data/input.json").write_text(
    json.dumps(self.input.to_dict(), indent=2),
    encoding="utf-8",
)

payload = json.loads(Path("data/input.json").read_text(encoding="utf-8"))
self.input.load_dict(payload)
```

For `KeyBinding`, only modifiers set to `True` are emitted (e.g., `{"type": "key", "key": 65}` or `{"type": "key", "key": 65, "ctrl": true}`).
