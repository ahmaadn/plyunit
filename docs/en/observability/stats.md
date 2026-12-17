# Stats and profiling

Opt-in counters and timings for profiling `plyunit` hot paths. All hooks are disabled by default with zero runtime overhead. Turn them off in shipping builds.

> Index: [../index.md](../index.md)

## 1. Available counters

| Stat | Owner | Units | Flag |
| --- | --- | --- | --- |
| `sprite_count`, `sprite_batch_count` | `Renderer.frame_profile` | items | `renderer.profile_enabled = True` |
| `custom_item_count` | `Renderer.frame_profile` | items | `renderer.profile_enabled = True` |
| `render_item_count`, `draw_call_count` | `Renderer.frame_profile` | count | `renderer.profile_enabled = True` |
| `render_total_ms`, `render_sort_ms`, `render_flush_ms` | `Renderer.frame_profile` | ms | `renderer.profile_enabled = True` |
| `update_nodes_ms`, `update_sync_ms`, `render_submit_ms` | `SceneUnit.frame_profile` | ms | `scene.profile_enabled = True` |
| `transform_dirty_count` | `SceneUnit.frame_profile` | count | `scene.profile_enabled = True` |
| `last_dirty_count`, `last_full_count`, `last_update_ms` | `SpatialIndex.stats` | count / ms | `SpatialIndex(cell_size=64.0, stats_enabled=True)` |
| `fixed_step_count` | `App` | count | Always tracked |

## 2. Renderer profile

```python
renderer.profile_enabled = True
# ... run a frame ...
fp = renderer.last_frame_profile
print(fp["sprite_count"], fp["draw_call_count"], fp["render_total_ms"])
```

When `profile_enabled` is `False`, `frame_profile` stays empty and counter updates are skipped.

## 3. SpatialIndex stats

```python
spatial = pu.SpatialIndex(cell_size=64.0, stats_enabled=True)
# ... run frames ...
print(spatial.stats.last_dirty_count)   # nodes upserted on the last flush
print(spatial.stats.last_full_count)    # nodes indexed by the last refresh_scene
```

Leave `stats_enabled=False` in release builds to avoid tracking extra stats state.

## 4. SceneUnit profile

```python
scene.profile_enabled = True
# ... run a frame ...
print(scene.last_frame_profile)
```

`transform_dirty_count` is sampled before `TransformStore.sync()` runs, showing how many nodes had dirty transforms entering the step.

## 5. Reading stats in an ImGui overlay

You can read these dictionaries inside an `ImGui` draw callback to build a live debug overlay. Turn the overlay off when running throughput benchmarks, since UI drawing affects frame timings.
