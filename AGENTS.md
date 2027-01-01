# plyunit

uv workspace monorepo for a 2D game engine (Python >=3.13; raylib core) plus a
unified native Rust extension (`plyunit._native`, PyO3 `abi3-py313`, optional
`rapier2d` physics). Windows is a first-class dev platform; bootstrap scripts
are bash and Rust cross-compilation runs in WSL Debian via `cargo-xwin`.

## Layout

- `packages/plyunit` — the engine, src layout. `plyunit/__init__.py` is a lazy
  facade (`__getattr__`): optional deps (`plyunit-vfs`, `imgui`) are not loaded
  by a plain `import plyunit`.
- `packages/plyunit-native` — Rust PyO3 `abi3-py313` crate that builds a single
  unified native module `plyunit._native` (exposing `buffer`, `batch`, `fb`,
  `particle`, and `transform` submodules), loaded centrally via
  `packages/plyunit/src/plyunit/native.py`. Cross-compiled in WSL Debian by
  `./scripts/build_native_wsl.sh`, which copies the built `_native.pyd` into
  `packages/plyunit/src/plyunit/` (workspace installs are editable, so the
  binary must land there; binaries are gitignored).
- `projects/*` — scaffolded standalone games (`plyunit-cli new <name> [--isolated]`),
  gitignored. Run from repo root: `uv run python projects/<name>/main.py`.
- `docs/en` + `docs/id` — bilingual MkDocs (mkdocs-static-i18n). Keep both
  languages in sync when changing a page.
- `examples/`, `benchmarks/` — root-level; root pyproject exposes `examples/` as
  a package (`plyunit-example` console script).

## Native extension (critical)

- `uv sync` on Windows installs `plyunit-native` as a lightweight metadata
  package; it does not compile Rust on Windows.
- Build/rebuild `_native.pyd` inside WSL Debian (keeping `CARGO_TARGET_DIR` and
  `XWIN_CACHE_DIR` under WSL `$HOME/.cache/`): `./scripts/build_native_wsl.sh`
  (one-time prereq in WSL: `sudo apt update && sudo apt install -y lld clang`).
- `Renderer` fail-fasts at init without the `.pyd` — there is intentionally no
  pure-Python draw fallback. Do not add one.
- The engine itself does not depend on NumPy, while user code is free to pass
  NumPy `ndarray`s or any PEP 3118 `Buffer` (`NativeBuffer`, `array.array`,
  `memoryview`) to engine buffer APIs.
- Bootstrap: `./init.sh` (installs `plyunit-cli` + runs `plyunit-cli init`); re-check anytime: `plyunit-cli verify`.

## Commands

- Tests, full suite: `uv run pytest` (headless — conftest MagicMock-mocks
  raylib, no GPU needed; ~600 tests, well under a minute).
- Single test file: `uv run pytest <path> --no-cov`. Paths inside
  `packages/plyunit` pick up that package's pytest addopts, which enforce
  `--cov-fail-under=85` — partial runs fail the gate without `--no-cov`.
- Lint: `uv run ruff check .` (ruff excludes `tests/` and
  `projects/*/scripts/plyunit/` from lint and format).
- Typecheck: `uv run pyrefly check` (pyrefly, not mypy; `bad-override` disabled
  globally; suppress with `# pyrefly: ignore [rule]`).
- Formatting: the repo is not `ruff format`-clean — format only files you touch.
- Examples: `uv run plyunit-example --list|--shapes|--physics`, or
  `uv run python examples/cli.py --tilemap`.
- Docs site: `uv run --group docs mkdocs serve` / `mkdocs build`.
- No CI exists — the commands above are the whole verification loop.

## Benchmarks / perf

- Bunny regression gates (exit non-zero below target): 8000 sprites @ >=60 FPS
  and 10000 @ >=30 FPS, e.g.
  `uv run python benchmarks/bunny_benchmark.py --bunnies 8000 --target-bunnies 8000 --target-fps 60 --fps-mode capped --duration-seconds 10`.
  SpatialIndex must stay OFF in bunny runs (they measure the flat batch path).
  Details: `docs/en/perf/regression-check.md`.
- Docs referencing a `plyunit-bunny-benchmark` console script are stale — use
  `benchmarks/bunny_benchmark.py` directly.

## Engine conventions

- Canonical hook names (see `docs/en/naming-convention.md`): `update(dt)`,
  `fixed_update(dt, step)`, `render_submit(queue)`, `draw(canvas)`. The `on_`
  prefix is only for one-time/event callbacks (`on_load`, `on_enter_tree`, ...).
  Never add synonyms such as `on_update`.
- Raylib is the sole game-engine backend and lives directly in `handler.py`,
  `rendering/` (`Canvas2D`, `UnifiedBufferBatch`), and `services/` (`Window`,
  `Camera2D`, `Assets`, `Audio`, `Input`/`Mouse`/`Gamepad`/`Touch`, `Shaders`,
  `Text`). ImGui (`services/imgui/`) is optional and lazy-loaded.
- Physics implementation lives directly in `services/physics/` (`service.py`
  wraps `plyunit._native.physics`; no separate port/protocol layer).

## Explicit lookups (no `_resolve_*` helpers)

Look up dependencies directly and explicitly where they are needed. Do not hide
lookups behind `_resolve_*` / `_get_*` wrappers or hand-written fallbacks.
`self.one(...)` already raises an error when the target is missing.

Do not:

```py
def _resolve_assets(self) -> Assets:
    assets = self.one_or_none("@Assets")
    if assets is None:
        raise RuntimeError("Assets not found")  # redundant fallback
    return assets


assets = self._resolve_assets()
```

Do:

```py
assets: Assets = self.one("@Assets")  # raises automatically if missing
```

- Required dependency: use `self.one(...)` with a type annotation on the target.
- Do not re-check the result for `None` or re-raise a custom error after `one()`.
- Use `self.one_or_none(...)` only when absence is a valid state with its own
  behavior, never as a step toward raising an error.
- When touching code that has such a helper, replace its call sites with the
  direct lookup and delete the helper.

## Explicit signatures (no `**kwargs` forwarding)
 
Do not accept `**kwargs` in a function only to pass it on to another call. List
every parameter that is needed, with its type, and pass each one explicitly.
 
Do not:
 
```py
def call(self, x: int, **kwargs):
    call_something(x, **kwargs)
```
 
Do:
 
```py
def call(self, x: int, y: int, /, *, scale: float = 1.0, visible: bool = True) -> None:
    call_something(x, y, scale=scale, visible=visible)
```
 
- Parameters that are identified by order go before `/` (positional-only).
- Parameters that are identified by name go after `*` (keyword-only).
- Use only the markers the signature needs: `/` alone, `*` alone, or both.
- Declare only the parameters that are actually used; add new ones explicitly.
- When touching code that forwards `**kwargs`, replace it with explicit
  parameters and update its call sites.

## Package layout

Everything below is under `packages/plyunit/src/plyunit/`. Services, nodes and
components are placed by lifetime: a service lives as long as the app, a node
lives in a scene's node tree, and a component attaches to a node.

`App`, `Service`, `Scene` and `Node` all derive from `Unit`, so they share one
query API (`one`, `one_or_none`, `group`, ...). `Component` attaches to a `Node`
only and is unique: a node cannot hold two components of the same type.

```text
plyunit/
  __init__.py  _lazy.py  # Lazy facade (module-level __getattr__)
  handler.py  native.py  _bootstrap.py  _config.py  _constants.py  _version.py
  core/                    # Base classes only, no concrete implementations
    app.py                 # App
    units/                 # Unit, NodeUnit, SceneUnit, ServiceUnit, registry, ...
    components/            # Component base class + registry only
      component.py  component_registry.py
    logging.py  schema_config.py  types.py
  events/                  # event_bus, signal
  nodes/                   # Generic nodes, not tied to one service
    <name_of_node>.py      # Subclass of `Node` (e.g. camera2d.py -> Camera2D)
    <name_of_node>/        # Node that needs several files (e.g. tilemap/)
      __init__.py  node.py  _<domain>.py  ...
  components/              # Generic components, not tied to one service
    <name_of_component>.py # Subclass of `Component` (e.g. sprite.py -> Sprite)
  rendering/               # Canvas, Renderer, frame buffer, UBR, ...
  services/                # Service(Unit), attached to the App
    <name_of_service>/     # e.g. assets, audio, input, physics, tilemap, ...
      __init__.py          # Public API + __all__ (lazy imports)
      service.py           # Main service orchestrator (e.g., Physics)
      schemas.py           # Schemas & loaders
      exceptions.py        # Domain-specific exceptions
      _constants.py        # Internal constants & static data
      _types.py            # Internal types / TypedDict / Enums
      _utils.py            # Service-local helpers
      _<domain>.py         # Focused internal module (e.g., _atlas.py)
      _models.py           # Dataclass models
      nodes/               # Nodes that only make sense with this service
        <name_of_node>.py       # e.g. physics/nodes/raycast2d.py -> RayCast2D
      components/          # Components that only make sense with this service
        <name_of_component>.py  # Subclass of `Component`
  utils/                   # Stateless helpers shared by several services
    io.py  paths.py  ffi.py  math/  data_structures/ ...
```

`nodes/`, `components/` and `services/` are siblings: each holds one kind of
thing. `core/` holds only the base classes they derive from.

### Where does a new thing go?

| What it is | Location |
| --- | --- |
| Base class (`Unit`, `Component`, registries) | `core/` |
| Service (app-lifetime) | `services/<name_of_service>/` |
| Node that only works with one service (e.g. `RayCast2D` needs `Physics`) | `services/<name_of_service>/nodes/` |
| Node usable without any specific service | `nodes/` |
| Component that only works with one service (e.g. `PhysicsBody`) | `services/<name_of_service>/components/` |
| Component usable without any specific service | `components/` |
| Helper used by one service only | `_utils.py` or `_<domain>.py` in that service |
| Stateless pure function used by several services (e.g. file and JSON reading in `utils/io.py`) | `utils/` |
| Needs state or app access (e.g. asset path resolution, caches) | Its own service (e.g. `Assets`), called via `self.one("@Assets")` |
| Shared types, Protocols, dataclasses | `schemas.py` / `_types.py` of the owning service, exported in its `__init__.py` |

Rules:

- `core/` never holds a concrete node, component or service. Implementations
  go to `nodes/`, `components/` or `services/`.
- A service-bound node or component does not go in the top-level `nodes/` or
  `components/` just because it is convenient. If removing the service would
  make it useless, it belongs inside that service.
- Create `nodes/` and `components/` inside a service only when there is
  something to put in them.
- A node or component reaches its service with an explicit lookup, never an
  import of the service internals:
  `physics: Physics = self.one("@Physics")` (raises automatically if the
  service is not active).
- Component or node: a component is unique per node. If a node needs several
  of the same thing, model it as child nodes, not components.
- Between services, runtime access goes through `one(...)`; import another
  service only for types, and only from its public `__init__.py`, never from
  its `_` modules. `utils/` must not call services.
- `__init__.py` must use lazy imports: expose the public names in `__all__` and
  import each one on first access through a module-level `__getattr__`, as the
  `plyunit/__init__.py` facade does.
- When adding a public class, export it from the owning `__init__.py` and update
  `docs/en` and `docs/id` together.

### Nodes and components with many files

Many files do not make something a service. A service exists only if it is
attached to the App for the app's lifetime. A node stays a node however many
files it has.

One node (or component) that needs several files gets a folder named after it,
laid out like a service without `service.py`:

```text
nodes/<name_of_node>/              # e.g. nodes/tilemap/
  __init__.py          # Public API + __all__ (lazy imports)
  node.py              # The node class (e.g. TilemapNode)
  schemas.py           # Schemas & loaders
  exceptions.py        # Domain-specific exceptions
  _constants.py        # Internal constants & static data
  _types.py            # Internal types / TypedDict / Enums
  _models.py           # Dataclass models
  _utils.py            # Helpers local to this node
  _<domain>.py         # Focused internal module (e.g., _autotile.py, _mesher.py)
```

A component uses the same layout with `component.py` as the main file
(`components/<name_of_component>/`).

- Start with a single file `<name>.py`. Turn it into a folder as soon as it needs
  private helpers, its own types, schemas or exceptions.
- Use only the file names you need; all of them are optional except
  `__init__.py` and the main file.
- `_` prefixed modules are private to the folder. Code outside imports only from
  the folder's `__init__.py`, never from its `_` modules.
- Algorithms and helpers used by that node alone stay in its private modules. If
  another node or service needs them: stateless and pure goes to `utils/`,
  stateful goes to a service reached via `self.one(...)`.
- One folder holds one node. Do not use a folder to group unrelated nodes.
- Grouping several nodes of one domain (e.g. `raycast2d.py` and `shapecast2d.py`)
  is a different case: a plain folder with one file per node and an `__init__.py`
  that exports them. If the domain needs a service, the folder goes inside the
  service (`services/physics/nodes/`), not into `nodes/`.

Known layout deviations (move when touched, do not add more):

- `core/components/` still holds concrete components (`sprite.py`,
  `transform.py`, `shape.py`, `mesh2d.py`, `nine_patch.py`, ...); they belong in
  top-level `components/`.
- `core/components/builtin.py` is to be deleted, not moved.
- `nodes/physics/` (`raycast2d.py`, `shapecast2d.py`) belongs in
  `services/physics/nodes/`.

## Engine scope (engine vs. user code)
 
The engine defines only the engine. Everything user-facing is defined by the
user, in their own project code (`projects/*`, `examples/`).
 
- Engine code (`services/*`, `rendering/`, `core/`, `utils/`) holds only the
  types the engine itself needs and its internal constants.
- Do not add user-side presets, default policies, or convenience wrappers to the
  engine. If a value or behavior is a choice a game would make, the game makes it.
- Do not add game-specific conventions (members, names, sizes, or layouts that
  only make sense for one kind of game).
- New engine APIs take what they need as explicit parameters instead of baking in
  defaults that encode a game's policy.
 
This applies to every service and every module in the engine, with no exceptions.

## Uniform memory loading & `load_disk()`

All asset loading in `packages/plyunit` must go through `plyunit.utils.io`
(`load_disk`, `read_bytes`, `read_text`, `read_json`, `is_file`, `is_dir`,
`list_dir`, `glob`) so dev mode (`.py` / `FolderVFS`) and built mode (`.exe` /
`PakVFS`) share the exact same memory-loading code path:

- Do not call `rl.LoadImage`, `rl.LoadSound`, `rl.LoadMusicStream`,
  `rl.LoadShader`, `rl.LoadFont`, or raw `open()` directly for game assets.
  (Writable OS outputs such as logs and screenshots stay on the real
  filesystem.)
- Do not add `vfs_*` prefixes in service code or `if is_pak_vfs():` branches
  outside `plyunit/utils/io.py`.
- For any asset decoded synchronously into C memory (`Image.from_memory`,
  `rl.LoadWaveFromMemory`, `rl.LoadFontFromMemory`, `load_from_memory`), wrap
  the raw byte read in `with load_disk(path, base_dir=...) as data:` and
  explicitly release the caller's local binding (`del data`) immediately after
  decode, **before** uploading to GPU or creating the owning handle.
  This prevents raw bytes, decoded CPU buffers, and GPU copies from overlapping
  in RAM.
- Exception (use-after-free prevention): streaming resources where Raylib
  continues reading from the encoded buffer pointer after load (e.g.
  `rl.LoadMusicStreamFromMemory`) **must not** use `load_disk()` / early
  `del data`. Retain the buffer on the owner record (e.g. `_Music.buffer`) for
  the stream's lifetime and clear it (`self.buffer = None`) only **after** the
  corresponding `rl.Unload*` call succeeds in `release()`.