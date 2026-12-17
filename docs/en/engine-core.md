# Engine core

How `App`, the unit hierarchy, services, `SceneManager`, and `Window` fit together.

## 1. Composition root

```python
import plyunit as pu

app = pu.init(pu.App(), pu.AppConfig(...))
app.run()
```

`pu.init` constructs and wires:

- `Window` (raylib window and frame clock)
- `Canvas2D`, `Renderer`, `Camera2D`
- `SceneManager`, `Assets`, `Animations`
- Optional `Physics`, `ImGui`, and `Audio` when enabled in `AppConfig`

Query any registered service by its `@Name` unique identifier:

```python
physics: pu.Physics = app.one("@Physics")
bus = scene.one_or_none("@EventBus", scope="global")
```

Use `one(...)` when the service is required (it raises if missing) and `one_or_none(...)` only when absence is valid.

## 2. App lifecycle

```text
pu.init(...)
app.run()
  on_load
  on_load_complete
  while running:
    on_start_frame
    fixed_update steps (0..max_substeps_per_frame)
    update(dt)          # user render pipeline
    on_end_frame
  SceneManager.shutdown
  on_unload
  service on_detach (reverse order)
  animations / assets / renderer cleanup
  close window
```

### App signals and hooks

| Hook / Signal | When it runs |
| --- | --- |
| `on_load` | Once before the main loop starts |
| `on_load_complete` | Right after `on_load` |
| `on_unload` | Once during shutdown, before services detach |
| `on_start_frame` / `on_end_frame` | Every wall-clock frame |
| `on_begin_update` / `on_end_update` | Around `fixed_update` on each fixed substep |
| `on_after_update` | After `fixed_update` returns on each substep |
| `on_fixed_update` | After transform sync (physics, timers, and tweens step here) |

```python
class GameApp(pu.App):
    def on_load(self) -> None:
        self.renderer.create_pass("world")
        self.scene_manager.push(MainScene())

    def fixed_update(self, dt: float, step: int) -> None:
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((24, 32, 48, 255))
        self.scene_manager.render(self.renderer)
        self.renderer.flush_all(camera=self.camera)
        self.window.end_drawing()

    def on_unload(self) -> None:
        pass
```

Call `self.quit()` to stop the loop cleanly. `App.run()` always runs shutdown once, unloading scenes, detaching services, cleaning up the renderer, and closing the window.

## 3. Unit hierarchy

| Class | Role |
| --- | --- |
| `Unit` | Base entity with name, tags, and registry queries (`one`, `one_or_none`, `group`) |
| `ServiceUnit` | Global singleton service (`is_unique=True`, queried via `"@Name"`) |
| `NodeUnit` | Scene-graph node with parent/children, `Transform`, and components |
| `SceneUnit` | Scene container owning `root` (`NodeUnit`) and `TransformStore` |

```text
App (ServiceUnit)
  services: SceneManager, Renderer, Physics?, ImGui?, Input?, EventBus?
  SceneManager stack
    SceneUnit
      root: NodeUnit
        children (NodeUnit...)
          components...
```

### Query scopes

```python
unit.one("@Camera2D", scope="global")         # global service registry
unit.one("Player", scope="scene")             # current scene registry
unit.one_or_none("@EventBus", scope="mixed")  # scene first, then global
```

- `ServiceUnit` queries always search the `global` scope.
- Unique names start with `@` (for example `"@Physics"`).
- Tag queries use `find_by_tag("enemy")` or `group("#enemy", scope="scene")`.

## 4. NodeUnit

```python
node = pu.NodeUnit(name="Hero", tags={"player"})
parent.attach(node)
parent.detach(node)
node.destroy()
```

### Lifecycle

| Hook | When it runs |
| --- | --- |
| `on_enter_tree` | After the subtree is registered and bound to `TransformStore` |
| `on_ready` | Once after `on_enter_tree`, once parents are ready |
| `on_exit_tree` | When leaving the scene tree (children first) |
| `update(dt)` | Every fixed step when active |
| `render_submit(renderer, context)` | Every render frame when visible |
| `draw(canvas)` | Only when custom drawing is used |

Because the entire subtree is registered before `on_enter_tree` runs, sibling and name queries work inside both `on_enter_tree` and `on_ready`.

### Tree mutation rules

| Operation | During traversal / fixed step | Behavior |
| --- | --- | --- |
| `attach` | Any time | Enters the hierarchy and registry immediately. First `update()` runs on the next fixed step; same-frame rendering still works. |
| `detach` / `destroy` | During traversal | Marked and hidden immediately; structural removal and `on_exit_tree` run at the end of the update pass. |
| `detach` / `destroy` | Outside traversal | Runs immediately. |

Nodes attached inside `SceneUnit.on_load()` are not delayed and update on the first fixed step.

### Transform

```python
node.transform.set_position(x, y)
node.transform.set_rotation(deg)
node.transform.set_scale(sx, sy)
world = node.world_transform_lerp()  # interpolated world transform for rendering
```

Always mutate transforms using `set_position`, `set_rotation`, and `set_scale` rather than assigning `local.position` directly, so `TransformStore` tracks dirty flags accurately.

### Components

```python
node.add_component(MyComponent())  # one instance per component type on a node
comp = node[MyComponent]
has_comp = node.has_component(MyComponent)
node.destroy_component(comp)
```

Component hooks: `on_attach`, `on_start`, `update`, `render_submit`, `on_destroy`.

### Flags and render state

```python
node.set_active(True)
node.set_visible(True)
node.set_scissor(world_rect)  # world-space AABB
node.set_blend_mode(pu.BlendMode.ADDITIVE)
node.set_shader(shader)
node.layer = 0
node.z_index = 0
node.y_sort_enabled = False
```

## 5. SceneUnit

```python
class Level(pu.SceneUnit):
    def on_load(self) -> None: ...
    def on_unload(self) -> None: ...
    def update(self, dt: float) -> None: ...
```

`SceneUnit` dispatches `update` and `render_submit` down its `NodeUnit` tree. To submit scene-level draws, attach a `NodeUnit` with `render_submit(renderer, context)` to `self.root`.

## 6. SceneManager

```python
from plyunit.services.scene_manager import SceneController, TransitionKind

sm = app.scene_manager  # or app.one("@SceneManager")

# Applied at the end of the fixed step via apply_pending()
sm.push(scene)
sm.pop()
sm.change(scene)
sm.replace_all(scene)

# Transition behavior and factory requests
sm.set_transition_behavior(SceneController(duration=0.35))
sm.request_transition(TransitionKind.PUSH, lambda: MenuScene())
sm.request_transition(TransitionKind.CHANGE, lambda: Level1())
```

Scene transitions are deferred until `scene_manager.apply_pending()` runs at the end of `fixed_update`, so the active tree is never swapped mid-update.

## 7. ServiceUnit

Services registered while the `App` is active receive `on_attach()` immediately and `on_detach()` in reverse order during shutdown.

```python
audio: pu.Audio = self.one("@Audio", scope="global")
audio.load_sound("sfx/jump.wav", sound_id="jump")
audio.play_sound("jump")
```

See [audio.md](audio.md) for full `Audio` usage.

## 8. Window, display modes, scaling, and clock

```python
window: pu.Window = app.one("@Window")
# Clock properties: dt, unscaled_dt, fixed_delta_time, alpha, accumulator, time_scale
```

- **Display modes (`pu.DisplayMode`)**: `WINDOWED`, `BORDERLESS`, `FULLSCREEN` via `window.set_display_mode(...)`.
- **Window sizing**: `window.set_window_size(w, h)`, `window.get_monitor_size()`, and `window.center_window()`.
- **Scale modes (`pu.ScaleMode`)**: `LETTERBOX`, `INTEGER`, `STRETCH`, `EXPAND` via `window.set_scale_mode(...)` and `window.set_virtual_size(w, h)`:

```python
with self.window.virtual_frame():
    self.window.clear_background((24, 32, 48, 255))
    self.scene_manager.render(self.renderer)
    self.renderer.flush_all(camera=self.camera)

self.window.begin_drawing()
self.window.present_virtual()
self.window.end_drawing()
```

- **Graphics controls**: `window.set_vsync(enabled)` (disables the FPS cap automatically when VSync is on to avoid judder), `window.set_always_run(...)`, `window.set_resizable(...)`, `window.set_texture_filter(...)`, and `window.set_letterbox_color(...)`.
- **Deferred screenshot**: `window.screenshot(path)` schedules a PNG capture right before `EndDrawing()`.
- **Interpolation**: `window.alpha` drives `world_transform_lerp()` between fixed steps. If a frame exceeds `max_substeps_per_frame`, leftover accumulator time is discarded to prevent a spiral of death.

## 9. Common pitfalls

| Issue | Solution |
| --- | --- |
| Calling `app.run()` before `pu.init()` | Always initialize with `pu.init(app, config)` first |
| Double-stepping physics | Let `on_fixed_update` drive `Physics.step()` |
| One-shot input firing multiple times under lag | Use `Input`/`Mouse` edge methods or gate on `app.is_first_fixed_step` |
| Querying a service from a node without global scope | Pass `scope="global"` with `"@Name"` |
| Mutating `local.position` directly | Use `node.transform.set_position(...)` |
| Creating thousands of `NodeUnit` objects for particles | Use `render_batch` or `ParticlePool` |

## 10. See also

- [getting-started.md](getting-started.md)
- [frame-execution-order.md](frame-execution-order.md)
- [cheatsheet.md](cheatsheet.md)
