# plyunit

A 2D game engine for Python (`>=3.13`) built on `raylib` and a unified native Rust extension (`plyunit-native`, PyO3 `abi3-py313`), with optional switchable `pymunk` physics and `ImGui` support.

**Status:** Active development (`v0.1.0`, pre-PyPI — install from source).  
**License:** [GPL-3.0](LICENSE) (copyleft — requires compatible open-source licensing for distributed games/forks).

## Why plyunit

- **Rust-backed 2D rendering, not a pure-Python loop:** Bulk sprite batching, framebuffers, particles, transforms, and contiguous buffers run in `plyunit._native` (Rust PyO3 `abi3-py313`) on top of `raylib`. Regression targets in [`benchmarks/bunny_benchmark.py`](benchmarks/bunny_benchmark.py) are 8,000 sprites at >=60 FPS and 10,000 sprites at >=30 FPS.
- **No mandatory NumPy dependency, full Buffer interop:** The engine itself does not depend on NumPy, while user code is free to use NumPy `ndarray`s (any numeric dtype or strided view) or any Python `Buffer` (`NativeBuffer`, `array.array`, `memoryview`) directly with engine buffer APIs.
- **Explicit frame & scene control:** You structure games with `App`, `SceneUnit`, `NodeUnit`, and `Component`, and own the render/step loop directly inside `fixed_update(dt, step)` and `update(dt)`.
- **Optional dependencies stay lazy:** `import plyunit` does not load `pymunk` or `imgui` unless you use them; physics sits behind an `IPhysics` port so backends can be swapped.
- **What it does not do:** There is no visual scene editor, no PyPI wheel yet, and no pure-Python draw fallback (`Renderer` fails fast if `plyunit._native` is not compiled).

## Quick start (from source)

Prerequisites:
- [uv](https://docs.astral.sh/uv/)
- Python `>=3.13`
- When rebuilding `plyunit._native.pyd`: WSL Debian with `cargo-xwin`, `lld`, and `clang` (`./scripts/build_native_wsl.sh`)

```bash
git clone https://github.com/ahmaadn/plyunit.git
cd plyunit
./init.sh          # sync workspace, configure git hooks, verify
./init.sh --shapes # ...and run the shapes example
```

Without bash (PowerShell / `just` / `make`):

```powershell
uv sync
uv run --no-sync python scripts/verify_install.py
uv run --no-sync python examples/cli.py --shapes
```

To rebuild `plyunit._native.pyd` inside WSL Debian (keeping all Rust artifacts off Windows storage):

```bash
sudo apt update && sudo apt install -y lld clang   # one-time in WSL Debian
./scripts/build_native_wsl.sh
```

## Monorepo packages

| Package | Role | README |
| --- | --- | --- |
| `plyunit` | Core 2D engine, unit/component tree, rendering, services | [packages/plyunit/README.md](packages/plyunit/README.md) |
| `plyunit-native` | Unified Rust extension (`plyunit._native`: `buffer`, `batch`, `fb`, `particle`, `transform`) | [packages/plyunit-native/README.md](packages/plyunit-native/README.md) |

## Create a game project

Scaffold a workspace-linked project under `projects/<name>` (gitignored):

```bash
./new_project.sh my_game
uv run python projects/my_game/main.py
```

Pass `--isolated` to embed a standalone copy of `plyunit` (and its compiled `.pyd`/`.so`) inside `projects/my_game/scripts/plyunit/` instead of tracking workspace engine edits.

## Examples, tests & benchmarks

```bash
uv run --no-sync python examples/cli.py --list  # list built-in examples
uv run --no-sync pytest                     # full headless test suite
uv run --no-sync ruff check .               # lint
uv run --no-sync pyrefly check              # typecheck
uv run --no-sync python -m benchmarks.bunny_benchmark --bunnies 8000 --target-bunnies 8000 --target-fps 60 --fps-mode capped --duration-seconds 10
```

Common shortcuts are also defined in [justfile](justfile) and [Makefile](Makefile).

## Documentation

Bilingual documentation (English and Indonesian) lives in [docs/en/](docs/en/) and [docs/id/](docs/id/):

```bash
uv run --no-sync --group docs mkdocs serve   # http://localhost:8000
```
