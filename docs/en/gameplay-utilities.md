# Gameplay utilities (`Timer`, `TweenAnimation`, animation events)

Optional services for delayed callbacks, coroutine sequences, property tweening, and animation completion signals.

Example: `uv run plyunit-example --tween`.

## Registration

`Timer`, `TweenAnimation`, and `EventBus` are opt-in and are not created by `pu.init`:

```python
import plyunit as pu

app = pu.init(MyApp(), pu.AppConfig(...))
timers = pu.Timer()
tweens = pu.TweenAnimation()
bus = pu.EventBus()  # optional, needed for "animation.finished" bus events
```

Query them anywhere with:

```python
timers: pu.Timer = app.one("@Timer")
tweens: pu.TweenAnimation = app.one("@TweenAnimation")
```

## Time bases

| Base | Driven by | Delta | Typical use |
| --- | --- | --- | --- |
| `"fixed"` | `on_fixed_update` | `fixed_delta_time` | Combat cooldowns, physics-synced timers |
| `"wall"` | `on_start_frame` | `unscaled_dt` | UI fades and menu transitions |
| `"scaled"` | `on_start_frame` | `dt` (`unscaled_dt * time_scale`) | Slow-motion / gameplay UI |

Each timer or tween picks one time base. Calling `service.pause()` freezes that service. When `window.time_scale == 0`, `"fixed"` and `"scaled"` pause while `"wall"` continues advancing. Call `timers.clear()` or `tweens.kill_all()` when unloading a scene if needed.

## Timer

```python
h = timers.delay(0.5, on_done, time_base="fixed")
h = timers.interval(
    1.0, on_tick, time_base="wall", count=5
)  # count=None repeats forever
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

You can yield `timers.wait(...)`, a `Tween`, a sequence, or a parallel group.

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
    .loop(2)  # total plays; -1 for infinite
    .on_complete(cb)
    .play()
)
tw.kill()
```

Fluent transform tweens write through `set_position`, `set_rotation`, and `set_scale` so `TransformStore` dirty flags stay accurate.

### Raw property tween

```python
tweens.tween(
    getter, setter, end, duration=0.2, easing="linear", time_base="fixed", autoplay=True
)
```

### Sequence and parallel

```python
a = tweens.to(t, 0.3, easing="quad_out", time_base="wall").position((10, 0))
b = tweens.to(t, 0.3, easing="quad_out", time_base="wall").position((10, 10))
tweens.sequence(a, b).on_complete(done).play()
tweens.parallel(a, b).play()  # use on different properties
```

### Killing tweens

```python
tw.kill()
tweens.kill_by_target(node.transform)
tweens.kill_by_tag("ui")
tweens.kill_all()
```

### Same-property conflict policy

Tweens are keyed by `(id(target), prop_name)`. Starting a new tween on the same property kills the previous tween without firing its `on_complete`. Parallel tweens on different properties run together.

### Easing functions

Built-in easings: `linear`, `quad_in`, `quad_out`, `quad_in_out`, `cubic_in`, `cubic_out`, `cubic_in_out`, `expo_in`, `expo_out`, `expo_in_out`, `back_out`, `elastic_out`.

```python
from plyunit.services.tween import EASINGS, get_easing
```

Do not tween the transform of a dynamic `PhysicsBody` without switching it to kinematic mode, as the physics solver will overwrite the position.

## Animation finished events

When a non-looping clip finishes, `AnimationController`:

1. Emits `controller.finished` with `(clip_name, controller)`.
2. Publishes `"animation.finished"` on `EventBus` (if registered) with `name`, `unit`, and `controller`.

```python
controller.finished.connect(handler)
bus.subscribe("animation.finished", handler)
```

Looping clips do not emit `finished`.
