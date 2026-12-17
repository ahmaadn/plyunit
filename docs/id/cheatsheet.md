# plyunit cheatsheet

## Bootstrap

```python
app = pu.init(MyApp(), pu.AppConfig.from_file("config.json"))
app.run()
```

## App hooks

```python
class MyApp(pu.App):
    def on_load(self) -> None:
        self.renderer.create_pass("world")
        self.scene_manager.push(MainScene())

    def fixed_update(self, dt: float, step: int) -> None:
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        if self.camera is not None:
            self.camera.update(self.window.unscaled_dt)
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((24, 32, 48, 255))
        self.scene_manager.render(self.renderer)
        self.renderer.flush_all(camera=self.camera)
        self.window.end_drawing()
```

`App.run()` mengatur frame timing dan fixed step, sedangkan `update(dt)` menjalankan render pipeline. Panggil `app.quit()` untuk keluar dengan rapi.

## Urutan fixed step

```text
begin_step
on_begin_update -> EventBus (early)
fixed_update (user) -> SceneManager.update -> TransformStore.sync -> apply_pending (user)
on_after_update -> on_end_update
on_fixed_update -> Physics / TweenAnimation / Timer
EventBus (late)
end_step
```

## Statistik profiling

```python
renderer.profile_enabled = True
scene.profile_enabled = True
spatial = pu.SpatialIndex(cell_size=64.0, stats_enabled=True)
print(app.fixed_step_count)
```

Detail: [observability/stats.md](observability/stats.md).

## Query

```python
self.one("@Physics", scope="global")
self.one("Player", scope="scene")
self.group("#enemy", scope="scene")
```

## Transisi scene tertunda

```python
from plyunit.services.scene_manager import TransitionKind

self.scene_manager.push(scene)
self.scene_manager.change(scene)
self.scene_manager.request_transition(TransitionKind.CHANGE, lambda: LevelScene())
```

## Rendering

```python
renderer.render_sprite(..., pass_name="world")
renderer.render_batch(..., pass_name="world")    # 1 texture, N posisi
renderer.render_sprites(..., pass_name="world")  # N texture, N posisi
renderer.render_custom(..., pass_name="world")
```
