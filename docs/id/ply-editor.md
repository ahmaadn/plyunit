# Panduan ply-editor

`ply-editor` (`projects/ply-editor/`) adalah editor desktop untuk `plyunit`. Kamu bisa menelusuri folder proyek game, mengedit map JSON orthogonal `plyunit.nodes.tilemap` (`version = "2.0"`), mengatur region image dan spritesheet, serta mengedit animasi.

`plyunit` tidak memakai format scene JSON karena scene dan node ditulis langsung di Python. Editor ini hanya menangani map tilemap, asset, dan animasi.

## 1. Prasyarat dan cara menjalankan

Kamu memerlukan Python `>=3.13`, `uv`, dan dependensi monorepo yang sudah disinkronkan dari root repositori (`uv sync`).

Jalankan editor dari root monorepo:

```bash
uv run python projects/ply-editor/main.py
```

Kamu juga bisa memakai shortcut pada `Makefile` atau `justfile` di root repositori:

```bash
make editor
# atau
just editor
```

Saat pertama kali dijalankan, layar awal memintamu membuka sebuah folder proyek. Setelah folder dipilih, editor membuat direktori `.ply-editor/` di dalamnya, memindai file di background thread (`os.scandir`), dan menyimpan path folder tersebut sebagai `last_project` di `projects/ply-editor/data/settings.json` agar otomatis dibuka kembali pada peluncuran berikutnya.

## 2. Tata letak antarmuka

Jendela utama terbagi menjadi lima area:

- Menu bar atas berisi menu `File`, `Edit`, dan `View`, nama proyek aktif, tombol `Play` / `Stop` untuk menjalankan `main.py` proyek pada child process, serta toggle tema gelap/terang.
- Sidebar kiri berisi enam tab: `Explorer`, `Layers`, `Tileset Palette`, `Objects`, `Assets`, dan `Settings`.
- Tab bar tengah dan viewport 2D yang menampilkan dokumen map, gambar, atau animasi aktif.
- Sidebar kanan yang berubah mengikuti jenis dokumen aktif (`MapInspectorPanel` untuk map, `AnimationProperties` untuk animasi, dan `AssetProperties` untuk gambar/asset).
- Panel bawah untuk `AnimationTimeline` (saat animasi dibuka), `MapAssetsPanel` (saat map dibuka dan diaktifkan di `View`), dan panel log `Console`.

Untuk mengatur panel yang tampil, buka menu `View`. Saat dokumen map aktif, menu `View` juga menyediakan toggle `Tile Grid`, `Chunk Grid`, `Origin Axes`, `Collision Overlay`, `Objects Overlay`, dan `Map Assets Panel`, serta aksi `Fit Map` dan `Zoom 100%`.

## 3. Mengelola proyek

### Membuka dan memindai ulang folder

Gunakan `File > Open Folder...` untuk memilih folder game. Jika ada perubahan file di luar editor, klik ikon refresh di `Explorer` atau pilih `File > Rescan Folder`.

### Panel Explorer

`Explorer` menampilkan struktur file hasil pemindaian. Kamu bisa mencari file lewat kotak pencarian, mengaktifkan `Editor files only` untuk menyembunyikan file selain gambar, map, dan konfigurasi, membuka lokasi file di file manager sistem, atau menghapus file map dengan dialog konfirmasi.

### Menjalankan proyek

Klik `Play` di sisi kanan menu bar atas untuk menjalankan `main.py` milik proyek aktif lewat `PlayService`. Output stdout dan stderr dikirim ke panel `Console` (`View > Console`). Klik `Stop` untuk menghentikan child process, atau cek status bar untuk melihat exit code saat proses selesai.

## 4. Mengedit map tilemap

Buat map baru melalui `File > New Map` (`Ctrl+N`) atau buka file JSON yang sudah ada melalui `File > Open Map...` maupun dengan mengkliknya di `Explorer`. Format map mengikuti skema `plyunit.nodes.tilemap` (`version = "2.0"`) yang dijelaskan di [tilemap-system.md](tilemap-system.md) dan [configuration-schemas.md](configuration-schemas.md#tilemap-and-tileset-configuration).

### Tool map

Pilih tool dari toolbar viewport atau tekan tombol pintasnya selama tidak ada input teks atau popup yang sedang aktif:

| Tombol | Tool | Fungsi |
| --- | --- | --- |
| `B` | Paint | Menempelkan GID aktif ke cell (drag klik kanan untuk menghapus) |
| `E` | Erase | Mengosongkan cell ke GID `0` |
| `G` | Fill | Flood-fill cell yang berdekatan dan bernilai sama pada layer aktif |
| `R` | Rect | Mengisi area persegi panjang hasil drag |
| `I` | Eyedropper | Mengambil GID di bawah kursor |
| `M` | Marquee select | Memilih area tile berbentuk persegi untuk copy, cut, paste, duplicate, atau delete |
| `V` | Select/move object | Memilih dan menggeser objek di dalam map |

Geser (pan) viewport map dengan klik tengah mouse atau `Space` + drag klik kiri. Putar scroll mouse untuk zoom. Tekan `F` untuk menyesuaikan map ke viewport atau `1` untuk zoom 100%.

### Layer, tileset, dan objek

Gunakan tab di sidebar kiri untuk mengelola isi map:

- `Layers` mengatur urutan layer, layer aktif, `visible`, `opacity`, `z_offset`, `physics_enabled`, `y_sort_enabled`, dan `render_mode` (`"auto"`, `"baked"`, `"tiles"`).
- `Tileset Palette` memilih GID tile aktif yang akan digambar.
- `Objects` menampilkan daftar objek map dan memfokuskan kamera ke objek pilihan.
- `Assets` di sidebar kiri menampilkan asset proyek; `Map Assets Panel` di panel bawah mendaftarkan tekstur gambar ke tileset map.

Semua perubahan masuk ke `HistoryService`, sehingga satu tarikan kuas atau drag digabung menjadi satu langkah undo (`Ctrl+Z` / `Ctrl+Y` atau `Ctrl+Shift+Z`).

### Collision shape per tile

Di inspector sidebar kanan untuk tile yang memiliki data physics, `PhysicsShapeEditor` menampilkan pratinjau tile dengan handle interaktif:

- `box`: geser 8 handle sudut atau tepi untuk mengubah ukuran, drag bagian dalam untuk menggeser offset, atau klik `Full Tile` untuk menyamakan ukuran dengan batas cell.
- `circle`: geser handle tengah untuk `offset` dan handle tepi untuk `radius`.
- `polygon`: geser handle titik (vertex), klik area kosong untuk menambah titik, atau klik kanan pada titik untuk menghapusnya (minimal 3 titik). Editor menampilkan peringatan jika poligon cekung atau saling berpotongan.

Setiap drag menyimpan satu `SetTilePhysicsCommand` saat tombol mouse dilepas. Kamu juga dapat mengatur `layer`, `mask`, `is_one_way`, `friction`, dan `restitution`. Menyimpan map akan menjalankan baking physics secara asinkron lewat `JobService` dan memperbarui status bar.

### Chunk kosong

Pada tab `Settings` di sidebar kiri, kamu dapat mengaktifkan pembersihan otomatis chunk kosong atau menghapus chunk kosong dari map aktif secara manual.

## 5. Mengedit gambar dan spritesheet

Klik file gambar di `Explorer` untuk membukanya di `ImageCanvas`:

- Scroll untuk zoom, dan geser viewport dengan klik tengah mouse atau `Space` + drag klik kiri.
- Gunakan tombol `Fit` dan `1:1` pada toolbar viewport untuk menyesuaikan tampilan gambar atau kembali ke ukuran asli.
- Atur grid overlay, region spritesheet (pilih, ubah nama, hapus), serta properti tekstur langsung di sidebar kanan (`AssetProperties`). Perubahan disimpan secara atomik ke file sidecar JSON milik asset.

## 6. Mengedit animasi

Buat animasi baru lewat `File > New Animation...` atau buka file animasi dari `Explorer`.

- `AnimationCanvas` di tengah menampilkan pratinjau clip aktif lengkap dengan opsi onion skin (`Onion Skin` di toolbar viewport).
- `AnimationTimeline` di bawah menampilkan blok frame proporsional tempat kamu bisa menambah, menduplikasi, memindahkan urutan, menghapus, dan mengubah durasi frame.
- `AnimationProperties` di sidebar kanan mengubah properti clip dan metadata frame.
- Geser viewport animasi dengan klik tengah mouse atau `Alt` + drag klik kiri (`Space` dipakai untuk play/pause di editor animasi).

## 7. Pintasan keyboard

| Pintasan | Konteks | Aksi |
| --- | --- | --- |
| `Ctrl+S` | Global (saat app/viewport aktif) | Simpan dokumen aktif |
| `Ctrl+Shift+S` | Global | Save As |
| `Ctrl+N` | Global | Buat map baru |
| `Ctrl+Z` | Global | Undo |
| `Ctrl+Y` atau `Ctrl+Shift+Z` | Global | Redo |
| `Ctrl+C` / `Ctrl+X` / `Ctrl+V` | Map | Copy, cut, paste tile atau objek terpilih |
| `Ctrl+D` / `Del` | Map | Duplikasi atau hapus tile atau objek terpilih |
| `F` / `1` | Map | Fit map / Zoom 100% |
| `B`, `E`, `G`, `R`, `I`, `M`, `V` | Map | Ganti tool map |
| `Space` + drag, atau drag tengah | Map, Image | Pan viewport |
| `Alt` + drag, atau drag tengah | Animation | Pan viewport |
| `Space` | Animation | Play atau pause |
| `Left` / `Right` | Animation | Mundur atau maju satu frame |
| `F` / `Del` | Animation | Fit animasi / Hapus frame terpilih |
| Scroll mouse | Semua viewport | Zoom in atau out |

Label menu saat ini menampilkan `F5` (`File > Rescan Folder`), `Ctrl+B` (`View > Left Sidebar`), dan `Ctrl+J` (`View > Right Sidebar`), namun ketiga pintasan keyboard tersebut belum terhubung ke handler input. Gunakan item menu atau tombol refresh di `Explorer` untuk menjalankannya.

## 8. File konfigurasi

| File | Cakupan | Isi |
| --- | --- | --- |
| `projects/ply-editor/data/settings.json` | Global | Daftar proyek terbaru, `last_project`, ukuran/status maximized jendela, `theme`, `exclude_folders` global, serta pengaturan font, spacing, dan warna UI |
| `<project>/.ply-editor/project.json` | Per proyek | Metadata proyek, nilai default map, dan override daftar exclude |
| `<project>/.ply-editor/editor.json` | Per proyek | Status UI tingkat proyek seperti `explorer_relevant_only`, `panels`, `sidebar`, `open_list`, dan `last_open` (state per-map disimpan di `metadata/maps/`) |
| `<project>/.ply-editor/metadata/<kind>/<relative-path>[.json]` | Per proyek | State khusus editor per file yang dikelola `MetadataService` (tidak dipakai runtime game), memakai envelope bersama (`schema_version`, `kind`, `target`, `data`). Target non-JSON menambahkan `.json` (misalnya `hero.png.json`), sedangkan target `.json` mempertahankan nama file (`hand.json`, `world.json`). Mendukung `animations/` (`asset_grids`), `maps/` (`camera`, `grid`, `active_layer`, `active_tool`, `snap_enabled`, `physics_snap_px`, `selected_tileset_gid`, `inspector_context`, `layer_ui`, `map_assets_visible`, `map_assets_thumb_size`), dan `assets/` (`camera`, `grid`, `show_grid`, `show_region_labels`, `selected_region_name`). Perubahan diskrit disimpan langsung; pan/zoom kamera di-debounce dan di-flush saat pindah tab, save, tutup, dan unload |

Di timeline animasi, tombol `+ Add Frames...` membuka pemilih asset dengan dua aksi: `Add Selected (N)` untuk menambahkan asset terpilih apa adanya, dan `Grid Frames...` (aktif saat tepat 1 asset atau region dipilih) untuk memotong sel grid menjadi `source_rect` eksplisit per frame tanpa membuat region asset. Frame Inspector juga menyediakan tombol `Grid...` di sebelah `Override source_rect` untuk memilih 1 sel pada frame yang sedang dipilih.

Semua penulisan file konfigurasi memakai metode penggantian atomik. File konfigurasi yang rusak akan kembali ke nilai default. Pemindai folder selalu mengecualikan `.ply-editor` dan `.git` selain pola yang tertulis di `exclude_folders`.

## 9. Pemeriksaan untuk kontributor

Jalankan perintah berikut dari root monorepo sebelum melakukan commit pada `projects/ply-editor/`:

```bash
uv run pytest projects/ply-editor/tests --no-cov
uv run ruff check projects/ply-editor
uv run pyrefly check projects/ply-editor
PYTHONPATH=projects/ply-editor uv run lint-imports --no-cache projects/ply-editor/.importlinter
```

Seluruh pemeriksaan yang sama tersedia lewat `make editor-check` atau `just editor-check`. Aturan arsitektur dan konvensi kode editor ada di `projects/ply-editor/AGENTS.md`.
