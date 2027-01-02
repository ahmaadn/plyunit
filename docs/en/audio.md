# Audio

Optional SFX, music streaming, and 2D spatial audio via the `Audio` service.

## Enable Audio

```python
import plyunit as pu

cfg = pu.AppConfig(
    title="Game",
    window_width=1280,
    window_height=720,
    assets_path="./data",
    target_fps=60,
    fixed_update_hz=60,
    max_frame_delta_time=0.25,
    max_substeps_per_frame=5,
    log_level="INFO",
    graphics=pu.GraphicsConfig(
        display_mode="windowed",
        scale_mode="letterbox",
        vsync=True,
        resizable=True,
        letterbox_color=(0, 0, 0, 255),
        map_mouse=True,
    ),
    audio=pu.AudioConfig(
        enabled=True,
        master_volume=1.0,
        sfx_volume=1.0,
        music_volume=0.8,
        max_voices=32,
        spatial_min_distance=50.0,
        spatial_max_distance=800.0,
        spatial_rolloff=1.0,
    ),
)
pu.init(MyApp(), cfg).run()
```

Query the service with `self.one("@Audio", scope="global")`.

## Load and play

```python
audio: pu.Audio = self.one("@Audio", scope="global")
jump = audio.load_sound("vfs://audio/sfx/jump.wav", asset_id="jump")
bgm = audio.load_music("vfs://audio/music/title.ogg", asset_id="bgm")

audio.play_sound(jump, volume=0.9)
audio.play_music(bgm, loop=True)
```

### 2D spatial audio

Bind a `NodeUnit` as the listener (or pass fixed coordinates) and play positional sounds:

```python
# Follow a NodeUnit's world position automatically each frame
audio.set_listener(player_node)

# Or set fixed listener coordinates
audio.set_listener(player_x, player_y)

audio.play_sound_at("jump", enemy_x, enemy_y, track=True)
```

| API | Behavior |
| --- | --- |
| `set_listener(node)` | Follows `node.transform.world.position` on `on_start_frame` |
| `set_listener(x, y)` | Sets a fixed listener position and clears node tracking |
| `clear_listener_follow()` | Stops node tracking and keeps the last `(x, y)` |
| `listener` | Current listener `(x, y)` coordinates |
| `listener_node` | Tracked `NodeUnit`, or `None` |

Music streams update once per wall-clock frame (`on_start_frame`).

## Sound bank JSON

```json
{
  "id": "main_bank",
  "base_path": ".",
  "entries": [
    {"id": "jump", "path": "sfx/jump.wav", "kind": "sound", "volume": 0.9},
    {"id": "bgm_title", "path": "music/title.ogg", "kind": "music", "volume": 0.6, "loop": true}
  ]
}
```

```python
audio.load_bank("vfs://audio/bank.json")
```

A bank's `base_path` is resolved relative to `AppConfig.assets_path` under the `vfs://` root (and entries may use explicit `vfs://` or `uid://` URIs). Supported formats depend on the raylib build (typically `.wav` and `.ogg`, and `.mp3` where enabled). See [configuration-schemas.md](configuration-schemas.md#audio-bank-configuration) for the full bank schema.

## Volume buses

- Effective SFX volume = `master * sfx * instance * spatial_attenuation`
- Effective music volume = `master * music * instance`

```python
audio.set_master_volume(0.8)
audio.set_sfx_volume(1.0)
audio.set_music_volume(0.5)
```

## AudioSource component

Attach `AudioSource` to any `NodeUnit` for entity-owned sound or music:

```python
from plyunit.services.audio.components import AudioSource

node = pu.NodeUnit(name="Enemy")
node.add_component(AudioSource("jump", auto_play=True, spatial=True, volume=0.9))
```

| Field | Notes |
| --- | --- |
| `kind` | `"sound"` or `"music"` |
| `spatial` | SFX only; tracks `transform.world.position` |
| `loop` | Music uses stream looping; SFX re-triggers when finished |
| `auto_play` | Starts playback in `on_start` |
| `destroy` | Stops the owned voice or music if still active |

## Limitations

- One active music stream at a time.
- One global listener (`set_listener`).
- `Camera2D` is not bound automatically; pass your player or camera target node to `set_listener()`.
- Bank `group` fields are metadata only and do not create separate mixer buses.
