# Unified Buffer Renderer (UBR)

`plyunit` draws all queued sprites and shaped text glyphs through `plyunit-native`, a Rust PyO3 (`abi3-py313`) extension that expands quads, uploads vertex buffers, and issues draw calls in one FFI call per flush group (`ubr_submit_frame`). There is no pure-Python sprite-drawing fallback.

## Installation and build

`uv sync` on Windows installs `plyunit-native` as a lightweight metadata package and does not compile Rust on Windows. Both build scripts include `rapier` and `imgui` by default (pass `--rapier` or `--imgui` to build only one optional feature), and keep all Rust artifacts under `$HOME/.cache/`:

```bash
# Windows (_native.pyd) via WSL Debian:
sudo apt update && sudo apt install -y lld clang   # one-time in WSL Debian
./scripts/build_native_wsl.sh

# Native Linux (_native.abi3.so) inside Linux/WSL:
./scripts/build_native_linux.sh

plyunit-cli verify
```

If the native extension is missing at runtime, `Renderer` raises a `RuntimeError` during initialization.

## How UBR works

1. Calls to `render_sprite`, `render_batch`, `render_sprites`, and `render_shaped_text` append sprite data into the native Rust Structure-of-Arrays (SoA) `FrameBuffer` with resolved UV coordinates.
2. `Renderer.flush_all()` groups items by pass and layer, then sorts by numeric GPU texture ID (or by depth/Y-sort key when enabled).
3. Each contiguous run is submitted via `UnifiedBufferBatch` to `plyunit._native.batch.ubr_submit_frame(...)` for quad expansion, VBO upload, and drawing in Rust.

`UnifiedBufferBatch.submit_frame` accepts `NativeBuffer`, `NativeArrayView`, NumPy `ndarray` (any numeric dtype or strided view), or any PEP 3118 `Buffer`. Contiguous `float32`/`uint8`/`int32`/`uint32` buffers matching the expected column dtype take the zero-copy read path.

Note that `Texture2D.texture_id` is a logical string asset ID. `UnifiedBufferBatch.texture_id(handle)` resolves the numeric GPU texture ID used by native runs.

Default `FrameBuffer` capacity is `16384` sprites (`AppConfig.max_sprites`).
