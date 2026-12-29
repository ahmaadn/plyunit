# Frame execution order

`App` mengatur frame timing dan jadwal fixed step. Subclass `App` mengimplementasikan `fixed_update(dt, step)` untuk simulasi deterministik dan `update(dt)` untuk render pipeline per frame.

> Index: [index.md](index.md) | Core: [engine-core.md](engine-core.md)

## Wall-clock frame

```text
start_frame          # memperbarui clock Window dan memicu on_start_frame
fixed_steps          # menjalankan 0..max_substeps_per_frame fixed step
App.update(dt)       # user hook, sekali per frame (render pipeline di sini)
end_frame            # memicu on_end_frame
```

`App.update(dt)` menerima scaled frame delta (`window.dt`). Engine tidak punya render pass otomatis: jika `update(dt)` tidak menggambar apa pun, layar akan kosong.

## Fixed step

```text
SceneManager.begin_step()
on_begin_update(dt)
EventBus.dispatch()              # event input awal (early drain)
App.fixed_update(dt, step)       # user hook
  SceneManager.update(dt)        # dipanggil oleh kode App Anda
  SceneManager.apply_pending()   # menerapkan transisi scene yang tertunda
on_after_update(dt)
on_end_update(dt)
on_fixed_update(dt)              # Physics, Timer, dan TweenAnimation berjalan di sini
EventBus.dispatch()              # event gameplay (late drain)
SceneManager.end_step()
```

`SceneManager.update(dt)` dan `SceneManager.apply_pending()` harus dipanggil oleh kode Anda di dalam `fixed_update`. Jika `apply_pending()` tidak dipanggil, transisi `push()` atau `change()` tidak akan pernah dijalankan.

### Aturan mutasi tree

| Operasi | Saat traversal / fixed step | Perilaku |
| --- | --- | --- |
| `attach` | Kapan saja | Langsung masuk hierarki dan registry; `update()` pertama berjalan di fixed step berikutnya. Render pada frame yang sama tetap jalan. |
| `attach` | Di dalam `SceneUnit.on_load()` | Tanpa jeda; langsung ikut update pada fixed step pertama. |
| `detach` / `destroy` | Saat update scene | Langsung disembunyikan; penghapusan struktur dan `on_exit_tree` berjalan di akhir fase update. |

## Render frame

Contoh implementasi standar `update(dt)`:

```python
def update(self, dt: float) -> None:
    if self.camera is not None:
        self.camera.update(self.window.unscaled_dt)
    self.renderer.reset_frame()
    self.window.begin_drawing()
    self.window.clear_background((24, 32, 48, 255))
    self.scene_manager.render(self.renderer)
    self.renderer.flush_all(camera=self.camera)
    # Opsional: self.one("@ImGui").frame(dt)
    self.window.end_drawing()
```

`Renderer.flush_all()` mengelola pemanggilan `camera.start_frame()` dan `camera.end_frame()` secara internal.

## Input dan EventBus drain

Saat terjadi lag, engine bisa menjalankan hingga `max_substeps_per_frame` fixed step dalam satu frame (atau nol kali jika frame sangat cepat). Batasi aksi one-shot memakai `App.is_first_fixed_step` atau gunakan edge method pada `Input`, `Mouse`, dan `Gamepad`. Jika listener `EventBus` perlu menerima event input pada early drain, lakukan polling input di `on_begin_update`.
