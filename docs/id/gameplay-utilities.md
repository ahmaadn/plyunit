# Utilitas gameplay (`Timer`, `TweenAnimation`, event animasi)

Service opsional untuk delay callback, coroutine sequence, tweening properti, dan sinyal selesainya animasi.

Contoh bawaan: `uv run plyunit-example --tween`.

## Registrasi

`Timer`, `TweenAnimation`, dan `EventBus` bersifat opsional dan tidak dibuat otomatis oleh `pu.init`:

```python
import plyunit as pu

app = pu.init(MyApp(), pu.AppConfig(...))
timers = pu.Timer()
tweens = pu.TweenAnimation()
bus = (
    pu.EventBus()
)  # opsional, diperlukan jika ingin mendengar "animation.finished" di EventBus
```

Ambil service di mana saja lewat:

```python
timers: pu.Timer = app.one("@Timer")
tweens: pu.TweenAnimation = app.one("@TweenAnimation")
```

## Time base

| Base | Dijalankan di | Delta | Penggunaan umum |
| --- | --- | --- | --- |
| `"fixed"` | `on_fixed_update` | `fixed_delta_time` | Cooldown combat, timer sinkron dengan physics |
| `"wall"` | `on_start_frame` | `unscaled_dt` | Fade UI dan transisi menu |
| `"scaled"` | `on_start_frame` | `dt` (`unscaled_dt * time_scale`) | Efek slow-motion dan UI gameplay |

Setiap timer atau tween memilih satu time base. Memanggil `service.pause()` membekukan service tersebut. Saat `window.time_scale == 0`, `"fixed"` dan `"scaled"` berhenti sedangkan `"wall"` tetap berjalan. Panggil `timers.clear()` atau `tweens.kill_all()` saat scene di-unload jika diperlukan.

## Timer

```python
h = timers.delay(0.5, on_done, time_base="fixed")
h = timers.interval(
    1.0, on_tick, time_base="wall", count=5
)  # count=None berulang selamanya
h.cancel()

timers.pause()
timers.resume()
timers.clear()
```

### Coroutine runner

```python
def cutscene():
    yield timers.wait(0.5, time_base="wall")
    yield (
        tweens
        .to(node.transform, 0.3, easing="quad_out", time_base="wall")
        .position((100, 50))
        .play()
    )
    yield timers.wait(0.2, time_base="wall")


coro = timers.run(cutscene())
coro.cancel()
```

Anda bisa melakukan `yield` pada `timers.wait(...)`, `Tween`, sequence, maupun parallel group.

## TweenAnimation

### Fluent transform tween

```python
tw = (
    tweens
    .to(node.transform, duration=0.3, easing="quad_out", time_base="wall")
    .position((x, y))
    .rotation(90)
    .scale((2, 2))
    .yoyo(True)
    .loop(2)  # total pemutaran; -1 untuk tak terbatas
    .on_complete(cb)
    .play()
)
tw.kill()
```

Fluent transform tween mengubah posisi, rotasi, dan skala melalui `set_position`, `set_rotation`, dan `set_scale` agar dirty flag di `TransformStore` tetap akurat.

### Raw property tween

```python
tweens.tween(
    getter, setter, end, duration=0.2, easing="linear", time_base="fixed", autoplay=True
)
```

### Sequence dan parallel

```python
a = tweens.to(t, 0.3, easing="quad_out", time_base="wall").position((10, 0))
b = tweens.to(t, 0.3, easing="quad_out", time_base="wall").position((10, 10))
tweens.sequence(a, b).on_complete(done).play()
tweens.parallel(a, b).play()  # gunakan untuk properti yang berbeda
```

### Menghentikan tween

```python
tw.kill()
tweens.kill_by_target(node.transform)
tweens.kill_by_tag("ui")
tweens.kill_all()
```

### Aturan konflik properti yang sama

Tween diindeks berdasarkan `(id(target), prop_name)`. Memulai tween baru pada properti yang sama otomatis menghentikan tween sebelumnya tanpa memanggil `on_complete`. Parallel tween pada properti berbeda dapat berjalan bersamaan.

### Fungsi easing

Easing bawaan: `linear`, `quad_in`, `quad_out`, `quad_in_out`, `cubic_in`, `cubic_out`, `cubic_in_out`, `expo_in`, `expo_out`, `expo_in_out`, `back_out`, `elastic_out`.

```python
from plyunit.services.tween import EASINGS, get_easing
```

Jangan melakukan tween pada transform milik dynamic `PhysicsBody` tanpa mengubahnya ke mode kinematic, karena physics solver akan menimpa posisinya.

## Event animation finished

Saat clip non-looping selesai diputar, `AnimationController`:

1. Mengirim signal `controller.finished` dengan `(clip_name, controller)`.
2. Mengirim event `"animation.finished"` ke `EventBus` (jika terdaftar) dengan `name`, `unit`, dan `controller`.

```python
controller.finished.connect(handler)
bus.subscribe("animation.finished", handler)
```

Clip yang di-loop tidak memicu event `finished`.
