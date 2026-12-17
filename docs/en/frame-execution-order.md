# Frame execution order

`App` owns frame timing and fixed-step scheduling. Your `App` subclass implements `fixed_update(dt, step)` for deterministic simulation and `update(dt)` for per-frame rendering.

> Index: [index.md](index.md) | Core: [engine-core.md](engine-core.md)

## Wall-clock frame

```text
start_frame          # updates Window clock and fires on_start_frame
fixed_steps          # runs 0..max_substeps_per_frame fixed steps
App.update(dt)       # user hook, once per frame (render pipeline lives here)
end_frame            # fires on_end_frame
```

`App.update(dt)` receives the scaled frame delta (`window.dt`). The engine has no automatic render pass: if `update(dt)` does not draw, nothing appears on screen.

## Fixed step

```text
SceneManager.begin_step()
on_begin_update(dt)
EventBus.dispatch()              # early input events
App.fixed_update(dt, step)       # user hook
  SceneManager.update(dt)        # called by your App
  SceneManager.apply_pending()   # applies queued scene transitions
on_after_update(dt)
on_end_update(dt)
on_fixed_update(dt)              # Physics, Timer, and TweenAnimation step here
EventBus.dispatch()              # late gameplay events
SceneManager.end_step()
```

`SceneManager.update(dt)` and `SceneManager.apply_pending()` are called by your code inside `fixed_update`. If you omit `apply_pending()`, queued `push()` or `change()` transitions never execute.

### Tree mutation rules

| Operation | During traversal / fixed step | Behavior |
| --- | --- | --- |
| `attach` | Any time | Enters hierarchy and registry immediately; first `update()` runs on the next fixed step. Same-frame rendering still works. |
| `attach` | During `SceneUnit.on_load()` | No delay; updates on the first fixed step. |
| `detach` / `destroy` | During scene update | Hidden immediately; structural removal and `on_exit_tree` run at the end of the update pass. |

## Render frame

A standard `update(dt)` implementation:

```python
def update(self, dt: float) -> None:
    if self.camera is not None:
        self.camera.update(self.window.unscaled_dt)
    self.renderer.reset_frame()
    self.window.begin_drawing()
    self.window.clear_background((24, 32, 48, 255))
    self.scene_manager.render(self.renderer)
    self.renderer.flush_all(camera=self.camera)
    # Optional: self.one("@ImGui").frame(dt)
    self.window.end_drawing()
```

`Renderer.flush_all()` manages `camera.start_frame()` and `camera.end_frame()` internally.

## Input and event drains

Under frame lag, the engine may run up to `max_substeps_per_frame` fixed steps in one frame (or zero steps if the frame was very fast). Gate one-shot actions on `App.is_first_fixed_step` or use the edge methods on `Input`, `Mouse`, and `Gamepad`. If you want `EventBus` listeners to see input events during the early drain, poll input in `on_begin_update`.
