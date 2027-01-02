# Audio

Service opsional `Audio` menyediakan pemutaran SFX, music stream, dan 2D spatial audio berbasis raylib.

## Mengaktifkan Audio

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

Ambil service ini lewat `self.one("@Audio", scope="global")`.

## Memuat dan memutar audio

```python
audio: pu.Audio = self.one("@Audio", scope="global")
jump = audio.load_sound("vfs://audio/sfx/jump.wav", asset_id="jump")
bgm = audio.load_music("vfs://audio/music/title.ogg", asset_id="bgm")

audio.play_sound(jump, volume=0.9)
audio.play_music(bgm, loop=True)
```

### 2D spatial audio

Bind sebuah `NodeUnit` sebagai listener (atau pakai koordinat statis) lalu putar suara berdasarkan posisi:

```python
# Otomatis mengikuti world position NodeUnit tiap frame
audio.set_listener(player_node)

# Atau gunakan koordinat statis
audio.set_listener(player_x, player_y)

audio.play_sound_at("jump", enemy_x, enemy_y, track=True)
```

| API | Perilaku |
| --- | --- |
| `set_listener(node)` | Mengikuti `node.transform.world.position` pada `on_start_frame` |
| `set_listener(x, y)` | Mengatur posisi listener statis dan melepas tracking node |
| `clear_listener_follow()` | Berhenti mengikuti node dan mempertahankan posisi `(x, y)` terakhir |
| `listener` | Koordinat `(x, y)` listener saat ini |
| `listener_node` | `NodeUnit` yang diikuti, atau `None` |

Music stream diperbarui sekali per wall-clock frame (`on_start_frame`).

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

`base_path` di dalam bank diselesaikan terhadap `AppConfig.assets_path` di bawah root `vfs://` (dan setiap entry juga dapat memakai URI `vfs://` atau `uid://` eksplisit). Format yang didukung bergantung pada build raylib (umumnya `.wav` dan `.ogg`, serta `.mp3` jika tersedia). Lihat [configuration-schemas.md](configuration-schemas.md#audio-bank-configuration) untuk skema lengkap.

## Volume bus

- Volume SFX efektif = `master * sfx * instance * spatial_attenuation`
- Volume music efektif = `master * music * instance`

```python
audio.set_master_volume(0.8)
audio.set_sfx_volume(1.0)
audio.set_music_volume(0.5)
```

## Component AudioSource

Pasang `AudioSource` ke `NodeUnit` jika suara atau musik terikat dengan entity tertentu:

```python
from plyunit.services.audio.components import AudioSource

node = pu.NodeUnit(name="Enemy")
node.add_component(AudioSource("jump", auto_play=True, spatial=True, volume=0.9))
```

| Field | Catatan |
| --- | --- |
| `kind` | `"sound"` atau `"music"` |
| `spatial` | Khusus SFX; mengikuti `transform.world.position` |
| `loop` | Music memakai stream loop; SFX diputar ulang saat selesai |
| `auto_play` | Mulai memutar saat `on_start` |
| `destroy` | Menghentikan voice atau music milik node ini jika masih aktif |

## Batasan

- Hanya satu music stream yang bisa aktif dalam satu waktu.
- Hanya satu listener global (`set_listener`).
- `Camera2D` tidak terhubung otomatis; kirim node player atau target kamera ke `set_listener()`.
- Field `group` di bank JSON hanya metadata dan tidak membuat mixer bus terpisah.
