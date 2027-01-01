<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/plyunit-logo-dark.svg" />
    <source media="(prefers-color-scheme: light)" srcset="docs/assets/plyunit-logo-light.svg" />
    <img alt="plyunit" src="docs/assets/plyunit-logo-light.svg" width="440" />
  </picture>
</p>

A 2D game engine for Python (`>=3.13`) built on `raylib` and a unified Rust extension (`plyunit._native`, PyO3 `abi3-py313`), with optional Rapier2D physics, virtual filesystem packaging, and `ImGui` support.

**Status:** Active development (pre-PyPI — install from source; `v1.0.0`).  
**License:** [GPL-3.0](LICENSE) (copyleft — distributed games and forks must comply with GPL-3.0).

## Why plyunit

- **Rust-backed 2D rendering & simulation:** Sprite batching (`batch`), framebuffers (`fb`), meshes (`mesh`), particles (`particle`), transforms (`transform`), and contiguous buffers (`buffer`) run in `plyunit._native` (Rust PyO3 `abi3-py313`) on top of `raylib`. The regression target in [`benchmarks/bunny_benchmark.py`](benchmarks/bunny_benchmark.py) (and `just bench-bunny`) is 8,000 sprites at >=60 FPS (10,000 sprites at >=30 FPS).
- **Explicit frame & scene control:** Games compose `App`, `SceneUnit`, `NodeUnit`, and `Component` and own simulation and rendering directly inside `fixed_update(dt, step)` and `update(dt)`.
- **Lazy, opt-in optional features:** `import plyunit` uses a lazy facade so optional packages (`plyunit-vfs`, `imgui-bundle`) are not loaded until used. Both build scripts include Rapier2D physics (`rapier2d 0.36.1`, `plyunit._native.physics`) and native ImGui rendering (`plyunit._native.imgui`) by default; pass `--rapier` or `--imgui` to build only a single feature.
- **What it does not do:** There is no PyPI wheel yet, no built-in visual scene editor in the core engine, and no pure-Python draw fallback (`Renderer` fails fast if `plyunit._native` is missing).

## Quick start (from source)

Prerequisites:
- [uv](https://docs.astral.sh/uv/)
- Python `>=3.13`
- When rebuilding `plyunit._native.pyd` on Windows: WSL Debian with `cargo-xwin`, `lld`, and `clang`

```bash
git clone https://github.com/ahmaadn/plyunit.git
cd plyunit
./init.sh          # install plyunit-cli globally, configure git hooks, uv sync, verify
./init.sh --shapes # ...and run the shapes example
```

Without bash (PowerShell):

```powershell
uv tool install --editable packages/plyunit-cli
plyunit-cli init
```

To build or rebuild `plyunit._native` inside WSL Debian / Linux (keeping Rust build artifacts under `$HOME/.cache/`):

```bash
# Windows (_native.pyd) via cargo-xwin in WSL Debian:
sudo apt update && sudo apt install -y lld clang   # one-time in WSL Debian
./scripts/build_native_wsl.sh                      # rapier + imgui (default)
./scripts/build_native_wsl.sh --rapier             # rapier only
./scripts/build_native_wsl.sh --imgui              # imgui only

# Native Linux (_native.abi3.so) inside Linux/WSL:
./scripts/build_native_linux.sh                    # rapier + imgui (default)
./scripts/build_native_linux.sh --rapier           # rapier only
./scripts/build_native_linux.sh --imgui            # imgui only
```

## Monorepo packages

| Package | Version | Role | Docs |
| --- | --- | --- | --- |
| `plyunit` | `1.0.0` | Core 2D engine, unit/component tree, rendering, services | [packages/plyunit/README.md](packages/plyunit/README.md) |
| `plyunit-native` | `1.0.0` | Unified Rust extension (`plyunit._native`: `buffer`, `batch`, `fb`, `mesh`, `particle`, `transform`, optional `physics`) | [packages/plyunit-native/README.md](packages/plyunit-native/README.md) |
| `plyunit-vfs` | `1.0.0` | Virtual File System (`FolderVFS` + binary `.pak` reader; optional `zstd`, `crypto`) | [docs/en/vfs-and-build.md](docs/en/vfs-and-build.md) |
| `plyunit-build` | `1.0.0` | `.pak` packer and Nuitka build CLI (`plyunit-build`) | [docs/en/vfs-and-build.md](docs/en/vfs-and-build.md) |
| `plyunit-cli` | `1.0.0` | Standalone project scaffolder & runner (`plyunit-cli`) | [docs/en/getting-started.md](docs/en/getting-started.md) |

## Create a game project

Install `plyunit-cli` globally once so you can run or scaffold projects from anywhere without `uv run`:

```bash
uv tool install --editable packages/plyunit-cli
```

Scaffold a standalone project under `projects/<name>` (gitignored, excluded from the root `uv.lock`, with its own `.venv` and `uv.lock`):

```bash
plyunit-cli new my_game
plyunit-cli run my_game          # from anywhere
# or inside the project folder:
cd projects/my_game && plyunit-cli run
```

Other commands: `plyunit-cli init`, `plyunit-cli verify`, `plyunit-cli list`, `plyunit-cli sync [name]`, `plyunit-cli build [name]`.

Common flags for `plyunit-cli new`:
- `--isolated` — embed a standalone copy of `plyunit` (and its compiled `.pyd`/`.so`) under `projects/my_game/scripts/plyunit/` with only core external deps in `pyproject.toml`.
- `--include vfs,build` — add optional `plyunit-vfs` / `plyunit-build` editable local path dependencies (every project always gets `plyunit-build.json`).
- `--no-sync` — skip running `uv sync` immediately after scaffolding.

## Examples, tests & benchmarks

```bash
uv run --no-sync python examples/cli.py --list   # list built-in examples
uv run --no-sync pytest                          # full headless test suite
uv run --no-sync ruff check .                    # lint
uv run --no-sync pyrefly check                   # typecheck
uv run --no-sync python -m benchmarks.bunny_benchmark --bunnies 8000 --target-bunnies 8000 --target-fps 60 --fps-mode capped --duration-seconds 10
```

Common shortcuts are also defined in [justfile](justfile) and [Makefile](Makefile).

## Documentation

Bilingual documentation (English and Indonesian) lives in [docs/en/](docs/en/) and [docs/id/](docs/id/):

```bash
uv run --no-sync --group docs mkdocs serve   # http://localhost:8000
```
