# Unified Buffer Renderer (UBR)

`plyunit` draws all queued sprites and shaped text glyphs through `plyunit-native`, a C extension that expands quads, uploads vertex buffers, and issues draw calls in one FFI call per flush group (`ubr_submit_frame`). There is no pure-Python sprite-drawing fallback.

## Installation and build

`plyunit-native` compiles automatically when you run `./init.sh` or `uv sync`:

- If a C compiler (`cl`, `gcc`, or `clang`) is on `PATH`, the `.pyd` or `.so` module is built and installed into `plyunit`. On Windows, MinGW-w64 `gcc` is selected automatically when MSVC is absent.
- If the native extension is missing at runtime, `Renderer` raises a `RuntimeError` during initialization.

If you installed a C compiler after an earlier `uv sync`, rebuild the extension with:

```bash
uv sync --reinstall-package plyunit-native
./verify.sh
```

## How UBR works

1. Calls to `render_sprite`, `render_batch`, `render_sprites`, and `render_shaped_text` append sprite data into the Structure-of-Arrays (SoA) `FrameBuffer` with resolved UV coordinates.
2. `Renderer.flush_all()` groups items by pass and layer, then sorts by numeric GPU texture ID (or by depth/Y-sort key when enabled).
3. Each contiguous run is submitted via `UnifiedBufferBatch` to `plyunit._native.batch.ubr_submit_frame(...)` for quad expansion, VBO upload, and drawing in C.

Note that `Texture2D.texture_id` is a logical string asset ID. `UnifiedBufferBatch.texture_id(handle)` resolves the numeric GPU texture ID used by native runs.

Default `FrameBuffer` capacity is `16384` sprites (`AppConfig.max_sprites`).
