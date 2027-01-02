# Virtual File System & Build System

`plyunit` splits runtime asset access and executable packaging into two focused workspace packages:

- **`plyunit-vfs`** (`packages/plyunit-vfs`) — lightweight runtime VFS (`FolderVFS`, `PakVFS`, `LayeredVFS`) with zero required third-party dependencies.
- **`plyunit-build`** (`packages/plyunit-build`) — Click CLI (`plyunit-build`) for packing `.pak` archives, generating `plyunit-build.json` + JSON Schema, and building Nuitka executables with **zero game-code changes**.

## Dev Mode vs. Built Mode

| Mode | Mounted VFS | Trigger |
| --- | --- | --- |
| Dev (`.py`) | `FolderVFS(cfg.assets_path)` | Automatic in `plyunit.init()` when `plyunit_vfs` is installed and nothing is mounted yet |
| Built (`.exe`, `assets_mode: "pak"`) | `PakVFS(exe_dir / pak_name)` | Explicit mount in generated `.build/_plyunit_entry.py` wrapper before calling the game entry |
| Built (`.exe`, `assets_mode: "folder"`) | None (or `FolderVFS` if `plyunit_vfs` is explicitly bundled) | Skips `.pak` packing and `PakVFS` mounting; ship assets via `nuitka_args` (e.g. `--include-data-dir=data=data`) |

There is no runtime `if exists("data.pak")` guessing. If `data.pak` is missing or corrupted in a built `.exe`, startup fails fast.

## Scaffolding a Project

```bash
# Standalone project with VFS and build config
plyunit-cli new mygame --include vfs,build

# Isolated project copying plyunit and plyunit_vfs into scripts/
plyunit-cli new mygame --isolated --include vfs,build
```

When `--include build` is passed, `plyunit-cli new` runs `plyunit-build init . --force` inside the project's environment so `plyunit-build.json` and `plyunit-build.schema.json` stay in sync with `BuildConfig`.

## CLI Commands (`plyunit-build`)

```bash
# Generate default plyunit-build.json + plyunit-build.schema.json
uv run plyunit-build init projects/mygame [--force] [--no-schema]

# Pack assets and build with Nuitka
uv run plyunit-build build projects/mygame [--dry-run] [--mode standalone|onefile|accelerated|module] [--compiler auto|msvc|mingw64|gcc|clang]

# Pack an assets folder directly
uv run plyunit-build pack projects/mygame/data -o projects/mygame/dist/data.pak [--compression none|zlib|zstd] [--encryption none|xor|aes256gcm] [--key-file path]

# List and verify entries inside a .pak archive
uv run plyunit-build inspect projects/mygame/dist/data.pak --verify

# Manage and audit centralized .meta.json registry
uv run plyunit-build meta sync projects/mygame
uv run plyunit-build meta prune projects/mygame
uv run plyunit-build meta audit projects/mygame
```

`PLYP` archives use **format version 2** with a content-addressable blob table:
identical files at different paths share one physical blob inside `.pak` (with
`AES-256-GCM` AEAD AAD bound to the blob's 32-byte SHA-256 `content_hash` so
shared encrypted blobs decrypt cleanly under every alias). Version 1 archives
are rejected.

During `pack`/`build`, `plyunit-build` validates `<assets_dir>/.meta.json`
(duplicate JSON keys, duplicate `uid`, duplicate `(domain, asset_id)`, missing
files) and dangling `image_path`/bank `path` references, refuses excluding
`.meta.json`, and reports duplicate-content source groups auto-deduplicated in
`.pak`.

## `plyunit-build.json`

Validated fail-fast: unknown keys, wrong types, invalid enums, missing `entry`/`assets_dir`, and inline secret fields (`key`, `xor_key`, `secret`, `encryption_key`) raise `ConfigError`. Supply keys via `PLYUNIT_PAK_KEY` or `--key-file`.

Common fields:

- Project/assets: `entry`, `entry_callable`, `assets_mode` (`"pak"` | `"folder"`), `assets_dir`, `assets_exclude`, `output_dir`, `output_name`, `pak_name`
- Nuitka build: `mode`, `compiler`, `jobs`, `lto`, `console`, `icon`, `remove_output`, `assume_yes_for_downloads`
- Imports/plugins: `include_packages`, `include_modules`, `nofollow_imports`, `enable_plugins`, `disable_plugins`
- Metadata/onefile: `product_name`, `company_name`, `file_version`, `file_description`, `onefile_tempdir_spec`, `onefile_no_compression`
- Archive: `compression` (`none` | `zlib` | `zstd`), `compression_level`, `encryption` (`none` | `xor` | `aes256gcm`), `verify_crc`, `verify_toc_hash`, `max_entry_size_mb`
- Escape hatch: `nuitka_args`

## Overlay Stack (`LayeredVFS`)

`LayeredVFS` is a generic priority-ordered stack for patches, mods, or DLC packs (highest `priority` wins; LIFO on ties):

```python
from plyunit_vfs import FolderVFS, LayeredVFS, PakVFS, mount

vfs = LayeredVFS()
vfs.add("base", PakVFS("data.pak"), priority=0)
vfs.add("patch", PakVFS("patch.pak"), priority=10)
mount(vfs)
```

## Security Model

- Custom binary `PLYP` format with pre-allocation bounds checks, per-entry `CRC32`, and optional TOC `SHA-256` / `HMAC-SHA256` digest.
- Bounded decompression protects against zip-bombs (`max_entry_bytes` and exact `raw_size` check).
- Strict path normalization rejects `..`, absolute paths, drive letters, null bytes, and escaping symlinks.
- Optional `aes256gcm` (`plyunit-vfs[crypto]`) provides authenticated encryption; `xor` is zero-dep obfuscation.
- Client-side keys embedded into `.build/_plyunit_entry.py` are defense-in-depth, not absolute DRM. Keep `.build/` gitignored. (`--dry-run` redacts the key from the generated wrapper.)

## Uniform Memory Loading & `load_disk()`

All asset loading in `packages/plyunit` goes through `plyunit.utils.io` (`load_disk`, `read_bytes`, `read_text`, `read_json`, `is_file`, `is_dir`, `list_dir`, `glob`):

- For assets decoded synchronously into C memory (`Image.from_memory`, `rl.LoadWaveFromMemory`, `rl.LoadFontFromMemory`, `load_from_memory`), wrap the read in `with load_disk(path, base_dir=...) as data:` and call `del data` immediately after decode, **before** GPU upload.
- **Exception (use-after-free prevention):** streaming resources where Raylib reads from the encoded buffer pointer after load (e.g. `rl.LoadMusicStreamFromMemory`) must retain the buffer on the owner record (e.g. `_Music.buffer`) and clear it only after `rl.Unload*` succeeds.
