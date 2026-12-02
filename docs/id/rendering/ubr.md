# Unified Buffer Renderer (UBR) — C-only

**Tidak ada fallback Python** untuk draw sprite. Satu FFI per flush grup:
`ubr_submit_frame` (expand + VBO upload + draw runs di native).

## Install (native builds by default)

plyunit belum ada di PyPI — gunakan workspace monorepo:

```bash
./init.sh   # setup penuh setelah clone, atau:
uv sync --package plyunit --extra native
```

`plyunit-native` **mencoba compile otomatis** saat install jika `cl`/`gcc`/`clang`
ada di PATH. **Tidak perlu** `PLYUNIT_BUILD_NATIVE=1`. Di Windows, `gcc`
MinGW-w64 dipilih otomatis saat MSVC tidak ada.

| Situasi | Perilaku |
|---------|----------|
| Compiler ada, build OK | `.pyd` terpasang → UBR aktif lewat bootstrap |
| Compiler tidak ada / build gagal | sync bisa sukses (meta only) → **fail-fast di `Renderer` init** |
| Skip compile sengaja | `PLYUNIT_SKIP_NATIVE_BUILD=1` |

Fallback MinGW manual (jarang diperlukan):

```powershell
cd packages/plyunit-native
python setup.py build_ext --inplace --compiler=mingw32
```

Tanpa ekstensi → `RuntimeError` fatal di `Renderer` / `ubr.init()`.

### Runtime: tidak ada toggle

**Jangan** `app.use_native_rendering()`. Native bukan opsi — sudah di-wire:

`plyunit._bootstrap.init` mengonstruksi `Canvas2D()` dan `UnifiedBufferBatch()`,
lalu menyuntikkannya ke `Renderer(canvas=…, ubr=…)`. Konstruksi hanya menyiapkan
buffer CPU. `app.init(cfg)` membuka window, menyiapkan camera default, lalu
memanggil `Renderer.init()` → `ubr.init(max_sprites)` saat GL context aktif.
Service opsional physics, ImGui, dan audio dibuat setelahnya, sebelum `on_load`.

Implementasi UBR raylib berada di `plyunit.rendering.ubr.UnifiedBufferBatch`.
`Renderer` dan `FrameBuffer` mendelegasikan resolusi texture ID GL dan
submit frame ke `UnifiedBufferBatch`.

Kalau `.pyd` load → dipakai. Kalau tidak → error jelas, bukan silent Python path.

## Layers

| Layer | Peran |
|--------|--------|
| API | `UnifiedBufferBatch.texture_id(handle)` / `submit_frame` |
| Domain | `FrameBuffer` SoA + sort/runs (no trig/UV expansion) |
| Binding | `rendering/ubr.py` binds rlgl → native |
| Native | `plyunit._plyunit_batch`: `ubr_init` / `ubr_submit_frame` |

## Flow

```
render_sprite / render_batch / render_sprites / render_shaped_text
           → FrameBuffer in-place (UV resolved)
flush_all  → sort by texture (ordinary layers) / depth/y-sort
           → ubr_submit_frame(...) per flush group (expand+upload+draw in C)
```

`Texture2D.texture_id` adalah logical string asset ID.
`batch.texture_id(handle)` me-resolve numeric GPU ID yang dipakai oleh `tex_id`
dan array run native; region memakai GPU ID milik parent-nya. `Renderer`
mendelegasikan pengambilan ID ke `UnifiedBufferBatch` dan tidak memakai
logical ID sebagai numeric batch key.
Shaped text carries a borrowed font-atlas handle and enters the same SoA path.

If a compiler was installed after an earlier sync left the extension missing:

```bash
uv sync --reinstall-package plyunit-native
./verify.sh
```

## API native

- `set_rlgl(dict)` — pointer rlgl dari proses raylib
- `ubr_init(max_sprites)`
- `ubr_submit_frame(pos, size, origin, rot, rgba, uv, starts, counts, tex, n, n_runs)`
- `ubr_shutdown()`

`MAX_SPRITES` default **16384** (satu konstanta, parameter `max_sprites`).
