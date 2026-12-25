# Research: Full Rust `plyunit._native` (PyO3 `abi3-py313`) & Engine NumPy Dependency Removal

Date: 2026-12-25

## Summary

Migrating `plyunit._native` from C (`setup.py` + `setuptools`) to a single **Rust PyO3 `0.30.1`** crate targeting **`abi3-py313`** and moving all Structure-of-Arrays (SoA) buffers into native Rust ownership removes the `numpy>=2.0.0` engine dependency (~26 MB in `.venv`) across the engine, examples, benchmarks, and tests while preserving unrestricted user-side NumPy / PEP 3118 `Buffer` interoperability. Cross-compilation runs exclusively inside WSL Debian via `cargo-xwin` (`x86_64-pc-windows-msvc`) with `CARGO_TARGET_DIR` and `XWIN_CACHE_DIR` stored under WSL `$HOME/.cache/`, leaving zero Rust build artifacts on Windows storage and copying only the single final `_native.pyd`.

## Primary Sources & Findings

### 1. PyO3 `0.30.1` + Stable ABI (`abi3-py313`)

- **Latest crate version** (verified via `cargo search pyo3` on 2026-12-25): `pyo3 = "0.30.1"`, `pyo3-ffi = "0.30.1"`.
- **MSRV & edition**: PyO3 0.30 requires Rust >= 1.85.0 (`crates.io/crates/pyo3`). Local WSL Debian toolchain is `rustc 1.101.0 (4fe83d837 2026-12-22)` with `x86_64-pc-windows-msvc` target installed.
- **Buffer Protocol in `abi3`**: CPython added the buffer protocol (`bf_getbuffer` / `bf_releasebuffer`, `Py_buffer`) to the Limited API / Stable ABI starting in **Python 3.11** (PEP 688 / CPython docs). Enabling `features = ["extension-module", "abi3-py313"]` enables both exporting buffers from custom `#[pyclass]` structs (`unsafe fn __getbuffer__`, `unsafe fn __releasebuffer__`) and consuming arbitrary Python buffers (`ffi::PyObject_GetBuffer`) under `abi3`.
- **Windows `raw-dylib` linking**: Modern PyO3 supports Windows MSVC cross-compilation without requiring a host Windows Python interpreter via Rust's `raw-dylib` linking against `python3.dll` (PyO3 user guide: cross-compiling). Fallback env vars (`PYO3_USE_RAW_DYLIB=0`, `PYO3_CROSS_LIB_DIR`) exist if needed.
- **Windows CPython extension precedence pitfall**: On Windows CPython 3.13, a version-specific binary (`_native.cp313-win_amd64.pyd`) is imported in preference to an `abi3` binary (`_native.pyd`). Because `packages/plyunit/src/plyunit/_native.cp313-win_amd64.pyd` (1.25 MB C build) previously existed, `scripts/build_native_wsl.sh` **must** delete `_native.*.pyd` before copying `plyunit_native.dll` to `_native.pyd`.

### 2. Buffer Protocol Safety Invariants

- **`Py_buffer` metadata lifetime**: `view.shape` and `view.strides` must point to memory that stays valid until `__releasebuffer__` is called. Both `NativeBuffer` and `NativeArrayView` store `buf_shape: [isize; 2]` and `buf_strides: [isize; 2]` inline in the heap-allocated `#[pyclass]` struct.
- **Object lifetime / refcounting**: `(*view).obj` must hold a strong reference to the exporting Python object (`slf.into_ptr()`), released by CPython after `__releasebuffer__`.
- **Mutation / reallocation guard**: Resizing or growing an owning `Vec` while any `memoryview` / `Py_buffer` export is live would cause dangling pointers (UB). Every owner (`NativeBuffer`, `NativeFrameBuffer`, `NativeParticlePool`, `NativeTransformStore`) maintains `buffer_exports: usize`, incremented in `__getbuffer__` and decremented in `__releasebuffer__`. Growth/resize operations raise `BufferError` when `buffer_exports > 0`.
- **Writable protection**: Read-only views (`NativeArrayView`, frozen `NativeBuffer`) reject `PyBUF_WRITABLE` requests with `BufferError`.
- **RAII typed/strided consumer guard**: Internal Rust consumers (`ubr_submit_frame`, `append_batch`, `append_shaped_text`, `step_physics`, `update_anim_clip`, `runs_from_ordered`, `build_runs`, `build_depth_runs`) fast-path downcast `NativeBuffer` / `NativeArrayView` and otherwise call `ffi::PyObject_GetBuffer(..., PyBUF_STRIDES | PyBUF_FORMAT)` (falling back to `PyBUF_SIMPLE`) wrapped in a `Drop` guard (`PyBufferGuard`). Contiguous, native-endian, matching-format, aligned buffers are read zero-copy; strided views (including negative strides) and other numeric dtypes (e.g. NumPy default `float64`/`int64`, Windows `l`/`L`, `f16`) are converted automatically.
- **Exporter compliance**: `fill_py_buffer` rejects `PyBUF_F_CONTIGUOUS` requests on non-trivial 2D buffers and sets `ndim = 1` when `PyBUF_ND` is not requested (`PyBUF_SIMPLE`).

### 3. Zero Python `list` Overhead Across the Rust–Python Boundary

- **`NativeFrameBuffer`** keeps `filtered_indices: Vec<i32>` and `ordered_indices: Vec<i32>` internally. `filter_pass(...)` returns only `usize`, and `plan_fast_dispatch()` returns only `(state_id, start, end)` run-group tuples. `prepare_flush_ordered_range(start, end)` / `prepare_flush_all()` perform opaque/depth sorting, scratch gather, and consecutive texture run building entirely in Rust.
- **`NativeParticlePool`** stores behavior index groups internally in CSR layout (`group_bids`, `group_offsets`, `group_indices: Vec<i32>`). `prepare_behavior_groups(n)` returns only `(behavior_id, group_slot)` pairs. `ParticleView` passes `(target_kind, a, b)` integers into explicit batch methods executed directly in Rust.
- **`NativeTransformStore.sync()`** returns a `NativeBuffer("i32", (k,))` instead of allocating a Python `list[int]`.
- **`ShapedText`**, **`TileMapCollider`**, **`SpriteSheetAnimation`**, **`Renderer.render_batch`**, **`Renderer.render_sprites`**, and benchmarks write directly into `NativeBuffer` without intermediate Python lists of tuples.

### 4. WSL Debian `cargo-xwin` Environment Audit

Observed on 2026-12-25:

- WSL distro: `Debian` (WSL 2, 952 GB free on `/`, 51 GB free on `D:\`).
- Installed: `rustc 1.101.0`, `cargo`, `rustup`, `cargo-xwin 0.25.0`, target `x86_64-pc-windows-msvc` & `x86_64-unknown-linux-gnu`.
- Missing (one-time apt install by user): `lld` (`lld-link`) and `clang` (`clang-cl`).
- Windows Python ABI: CPython `3.13.14` MSC v.1944 AMD64 (`.cp313-win_amd64.pyd`; also loads `abi3` `_native.pyd`).
- Cache isolation: `CARGO_TARGET_DIR=$HOME/.cache/plyunit-native-target`, `XWIN_CACHE_DIR=$HOME/.cache/plyunit-xwin`.

### 5. Migration Inventory

| Legacy C Module | Rust Module | Key Changes |
|---|---|---|
| `src/native_init.c` | `src/lib.rs` | `#[pymodule(name = "_native")]`, adds 5 submodules (`buffer`, `batch`, `fb`, `particle`, `transform`) |
| *(new)* | `src/buffer.rs` | Polymorphic `NativeBuffer(dtype, shape)` (`f32`/`f64`/`i32`/`u32`/`u8`/`bool`), `NativeArrayView`, `PyBufferGuard`, `clamp_reflect_2d` |
| `src/module.c` + `src/ubr.c` + `include/plyunit_batch.h` | `src/batch.rs` | 1:1 port of rlgl/GL dispatch, VAO/VBO/EBO staging, `ubr_submit_frame` accepting any buffer |
| `src/fb_fast.c` | `src/fb.rs` | Native-owned 14 SoA + 10 scratch `Vec`s, `append_batch`, `append_shaped_text`, `filter_pass`, `plan_fast_dispatch`, `prepare_flush_*`, `runs_from_ordered`, `build_runs`, `build_depth_runs` |
| `src/particle_fast.c` | `src/particle.rs` | Native-owned 27 numeric SoA `Vec`s + `Vec<Py<PyAny>>` textures + `Xoshiro256PlusPlus` RNG, direct `&mut NativeFrameBuffer` submission, explicit `ParticleView` batch ops |
| `src/transform_fast.c` | `src/transform.rs` | 1:1 port of `NativeTransformStore`, `parent < child` topo invariant, swap-with-last `unbind`, `sync()` returning `NativeBuffer("i32", ...)` |

### 6. Removed Engine-Side NumPy Dependencies

- Engine: `packages/plyunit/pyproject.toml`, `native.py`, `rendering/frame_buffer.py`, `rendering/ubr.py`, `rendering/renderer.py`, `services/text/_models.py`, `services/text/service.py`, `services/particles/_models.py`, `services/particles/_utils.py`, `services/particles/_tilemap_collider.py`, `services/particles/_particle_view.py`, `services/particles/service.py`.
- Examples & Benchmarks: `examples/example_particles.py`, `examples/example_streaming_texture.py`, `benchmarks/bunny_benchmark.py`, `benchmarks/shapes_benchmark.py`, `benchmarks/profile_shapes.py`.
- Tests: `test_native.py`, `test_transform_store.py`, `test_frame_buffer_ubr.py`, `test_render_sprites.py`, `test_text_font.py`, `test_ubr.py`, `test_particle_native.py`, `test_particle_pool.py`, `rendering_fakes.py`.
- Docs (`en` & `id`): `getting-started.md`, `batch-render.md`, `assets-tilemap-particles.md`, `rendering/queued-submit.md`, `rendering/best-practices.md`.
