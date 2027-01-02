# Virtual File System & Build System

`plyunit` memisahkan akses aset runtime dan packaging executable ke dua package workspace:

- **`plyunit-vfs`** (`packages/plyunit-vfs`) — VFS runtime ringan (`FolderVFS`, `PakVFS`, `LayeredVFS`) tanpa dependency eksternal wajib.
- **`plyunit-build`** (`packages/plyunit-build`) — CLI Click (`plyunit-build`) untuk membuat arsip `.pak`, men-generate `plyunit-build.json` + JSON Schema, dan mem-build executable Nuitka **tanpa mengubah kode game**.

## Mode Dev vs. Mode Build

| Mode | VFS Aktif | Pemicu |
| --- | --- | --- |
| Dev (`.py`) | `FolderVFS(cfg.assets_path)` | Otomatis di `plyunit.init()` bila `plyunit_vfs` terpasang dan belum ada VFS ter-mount |
| Build (`.exe`, `assets_mode: "pak"`) | `PakVFS(exe_dir / pak_name)` | Mount eksplisit di wrapper `.build/_plyunit_entry.py` sebelum memanggil entrypoint game |
| Build (`.exe`, `assets_mode: "folder"`) | Tidak ada (atau `FolderVFS` bila `plyunit_vfs` sengaja di-bundle) | Melewati packing `.pak` dan mount `PakVFS`; salin aset lewat `nuitka_args` (mis. `--include-data-dir=data=data`) |

Tidak ada tebakan runtime `if exists("data.pak")`. Jika `data.pak` hilang atau rusak di `.exe`, aplikasi langsung *fail-fast* saat startup.

## Membuat Proyek Baru

```bash
# Proyek standalone dengan VFS dan konfigurasi build
plyunit-cli new mygame --include vfs,build

# Proyek terisolasi (menyalin plyunit dan plyunit_vfs ke scripts/)
plyunit-cli new mygame --isolated --include vfs,build
```

Saat `--include build` dipakai, `plyunit-cli new` menjalankan `plyunit-build init . --force` di dalam environment project agar `plyunit-build.json` dan `plyunit-build.schema.json` selalu sinkron dengan `BuildConfig`.

## Perintah CLI (`plyunit-build`)

```bash
# Generate plyunit-build.json + plyunit-build.schema.json default
uv run plyunit-build init projects/mygame [--force] [--no-schema]

# Pack aset dan build dengan Nuitka
uv run plyunit-build build projects/mygame [--dry-run] [--mode standalone|onefile|accelerated|module] [--compiler auto|msvc|mingw64|gcc|clang]

# Pack folder aset secara langsung
uv run plyunit-build pack projects/mygame/data -o projects/mygame/dist/data.pak [--compression none|zlib|zstd] [--encryption none|xor|aes256gcm] [--key-file path]

# Lihat dan verifikasi isi arsip .pak
uv run plyunit-build inspect projects/mygame/dist/data.pak --verify

# Kelola dan audit registry terpusat .meta.json
uv run plyunit-build meta sync projects/mygame
uv run plyunit-build meta prune projects/mygame
uv run plyunit-build meta audit projects/mygame
```

Arsip `PLYP` memakai **format versi 2** dengan tabel blob content-addressable:
file identik di path berbeda berbagi satu blob fisik di dalam `.pak` (dengan AAD
`AES-256-GCM` terikat ke `content_hash` SHA-256 32 byte milik blob sehingga blob
terenkripsi dapat didekripsi valid di semua alias path). Arsip versi 1 ditolak.

Saat `pack`/`build`, `plyunit-build` memvalidasi `<assets_dir>/.meta.json`
(duplikat key JSON, duplikat `uid`, duplikat `(domain, asset_id)`, file hilang)
dan referensi rusak `image_path`/bank `path`, menolak pengecualian `.meta.json`,
serta melaporkan grup file duplikat yang otomatis dideduplikasi di `.pak`.

## `plyunit-build.json`

Divalidasi *fail-fast*: unknown key, tipe salah, enum tidak valid, `entry`/`assets_dir` tidak ada, serta field rahasia inline (`key`, `xor_key`, `secret`, `encryption_key`) langsung melempar `ConfigError`. Berikan key lewat env var `PLYUNIT_PAK_KEY` atau `--key-file`.

Grup field utama:

- Proyek/aset: `entry`, `entry_callable`, `assets_mode` (`"pak"` | `"folder"`), `assets_dir`, `assets_exclude`, `output_dir`, `output_name`, `pak_name`
- Build Nuitka: `mode`, `compiler`, `jobs`, `lto`, `console`, `icon`, `remove_output`, `assume_yes_for_downloads`
- Import/plugin: `include_packages`, `include_modules`, `nofollow_imports`, `enable_plugins`, `disable_plugins`
- Metadata/onefile: `product_name`, `company_name`, `file_version`, `file_description`, `onefile_tempdir_spec`, `onefile_no_compression`
- Arsip: `compression` (`none` | `zlib` | `zstd`), `compression_level`, `encryption` (`none` | `xor` | `aes256gcm`), `verify_crc`, `verify_toc_hash`, `max_entry_size_mb`
- Escape hatch: `nuitka_args`

## Overlay Stack (`LayeredVFS`)

`LayeredVFS` adalah stack generik berprioritas untuk patch, mod, atau DLC (`priority` tertinggi menang; LIFO jika seri):

```python
from plyunit_vfs import LayeredVFS, PakVFS, mount

vfs = LayeredVFS()
vfs.add("base", PakVFS("data.pak"), priority=0)
vfs.add("patch", PakVFS("patch.pak"), priority=10)
mount(vfs)
```

## Model Keamanan

- Format biner `PLYP` kustom dengan validasi batas sebelum alokasi, `CRC32` per entry, dan opsional digest `SHA-256` / `HMAC-SHA256` atas seluruh TOC.
- Dekompresi terbatas mencegah *zip-bomb* (`max_entry_bytes` dan cek `raw_size` eksak).
- Normalisasi path ketat menolak `..`, path absolut, drive letter, null byte, dan symlink yang keluar dari folder aset.
- Opsi `aes256gcm` (`plyunit-vfs[crypto]`) menyediakan enkripsi terautentikasi; `xor` adalah obfuscation tanpa dependency tambahan.
- Key client-side yang disematkan ke `.build/_plyunit_entry.py` bersifat *defense-in-depth*, bukan DRM absolut. Pastikan `.build/` tetap di-gitignore. (`--dry-run` meredaksi key dari wrapper yang dibuat.)

## Uniform Memory Loading & `load_disk()`

Semua pemuatan aset di `packages/plyunit` wajib lewat `plyunit.utils.io` (`load_disk`, `read_bytes`, `read_text`, `read_json`, `is_file`, `is_dir`, `list_dir`, `glob`):

- Untuk aset yang di-decode sinkron ke memori C (`Image.from_memory`, `rl.LoadWaveFromMemory`, `rl.LoadFontFromMemory`, `load_from_memory`), bungkus pembacaan dengan `with load_disk(path, base_dir=...) as data:` lalu panggil `del data` segera setelah decode, **sebelum** upload ke GPU.
- **Pengecualian (pencegahan use-after-free):** resource streaming di mana Raylib tetap membaca pointer buffer terenkode setelah load (mis. `rl.LoadMusicStreamFromMemory`) wajib menyimpan buffer di owner record (mis. `_Music.buffer`) dan baru mengosongkannya setelah `rl.Unload*` berhasil.
