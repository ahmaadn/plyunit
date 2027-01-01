# plyunit-native

Unified Rust (PyO3 `0.30.1`, `abi3-py313`) extension for [plyunit](../plyunit)
(`plyunit._native`, exposing submodules `buffer`, `batch`, `fb`, `particle`, and
`transform`).

The engine itself has no NumPy dependency and no pure-Python draw fallback. User
code is free to pass NumPy `ndarray`s (any numeric dtype or strided view) or any
PEP 3118 `Buffer` (`NativeBuffer`, `array.array`, `memoryview`) directly to
engine buffer APIs. `uv sync` on Windows only
installs this package as a lightweight metadata package — Rust compilation runs
inside WSL Debian via `cargo-xwin`, keeping Windows disk completely free of Rust
toolchains and `target/` directories.

## Build (WSL Debian -> Windows `_native.pyd`)

One-time prerequisite in WSL Debian:

```bash
sudo apt update && sudo apt install -y lld clang
```

Build and install the single final binary into `packages/plyunit/src/plyunit/_native.pyd`:

```bash
cd /mnt/d/Dev/\!Project-Me/plyunit
./scripts/build_native_wsl.sh                  # rapier + imgui (default)
./scripts/build_native_wsl.sh --rapier         # rapier only
./scripts/build_native_wsl.sh --imgui          # imgui only
./scripts/build_native_wsl.sh --rapier --imgui # both explicitly
```

The script puts `CARGO_TARGET_DIR` and `XWIN_CACHE_DIR` inside WSL `$HOME/.cache/`
and removes any stale `_native.*.pyd` binary (CPython 3.13 prioritizes
`_native.cp313-win_amd64.pyd` over `abi3` `_native.pyd`).

## Build (Linux / WSL -> `_native.abi3.so`)

Requires `cargo` and a C compiler (`cc`, e.g. `build-essential`). Build and install
into `packages/plyunit/src/plyunit/_native.abi3.so`:

```bash
cd /mnt/d/Dev/\!Project-Me/plyunit
./scripts/build_native_linux.sh                  # rapier + imgui (default)
./scripts/build_native_linux.sh --rapier         # rapier only
./scripts/build_native_linux.sh --imgui          # imgui only
./scripts/build_native_linux.sh --rapier --imgui # both explicitly
```

Uses the same `CARGO_TARGET_DIR` (`$HOME/.cache/plyunit-native-target`; Linux
outputs to `release/`, separate from Windows `x86_64-pc-windows-msvc/release/`),
removes stale `_native.cpython-*.so`, `_native.abi3.so`, and `_native.so`, and
installs `_native.abi3.so` alongside `_native.pyd` without conflict.

## Verify

From the monorepo root: `./verify.sh` (or `uv run python scripts/verify_install.py`).

## Layout

```text
Cargo.toml                # PyO3 0.30.1 cdylib (abi3-py313)
pyproject.toml            # Pure hatchling meta-package for Windows uv sync
src/lib.rs                # Root plyunit._native module aggregator
src/buffer.rs             # Polymorphic NativeBuffer + NativeArrayView + PyBufferGuard
src/batch.rs              # plyunit._native.batch (UBR expand/upload/glDrawElements)
src/fb.rs                 # plyunit._native.fb (native-owned FrameBuffer SoA + sort/gather/runs)
src/particle.rs           # plyunit._native.particle (native-owned ParticlePool SoA + RNG + batch ops)
src/transform.rs          # plyunit._native.transform (native-owned TransformStore SoA + topo sync)
python/plyunit_native/    # Meta helper package
```
