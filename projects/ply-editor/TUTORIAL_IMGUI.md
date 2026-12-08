# Tutorial Lengkap Dear ImGui untuk Python (imgui-bundle + plyunit)

Tutorial ini membahas Dear ImGui di Python dari nol sampai arsitektur editor
lengkap: konsep dasar, instalasi, katalog widget, layout, styling, integrasi
dengan plyunit, sampai jebakan-jebakan umum (beserta cara menghindarinya).

Semua contoh kode sudah diuji dengan:

- Python 3.13
- `imgui-bundle` 1.92.900
- `pyopengl` 3.1.10
- `raylib` 6.0.1 (host window/OpenGL)
- plyunit (workspace monorepo ini)

Kode referensi hidup: `projects/ply-editor/` — base aplikasi editor
dengan arsitektur Shell + Context + Layer (lihat §21).

---

## Daftar Isi

1. [Apa itu Dear ImGui](#1-apa-itu-dear-imgui)
2. [Instalasi](#2-instalasi)
3. [Konsep Inti](#3-konsep-inti)
4. [Aplikasi Minimal dengan plyunit](#4-aplikasi-minimal-dengan-plyunit)
5. [Window](#5-window)
6. [Teks dan Label](#6-teks-dan-label)
7. [Tombol dan Toggle](#7-tombol-dan-toggle)
8. [Input Nilai (drag, slider, input)](#8-input-nilai-drag-slider-input)
9. [Input Teks](#9-input-teks)
10. [Pilihan (combo, list, selectable)](#10-pilihan-combo-list-selectable)
11. [Tree dan Header](#11-tree-dan-header)
12. [Tab](#12-tab)
13. [Tabel](#13-tabel)
14. [Menu Bar](#14-menu-bar)
15. [Popup dan Tooltip](#15-popup-dan-tooltip)
16. [Progress Bar dan Plot](#16-progress-bar-dan-plot)
17. [Color Picker](#17-color-picker)
18. [Layout](#18-layout)
19. [Styling](#19-styling)
20. [ID dan Aturan Label](#20-id-dan-aturan-label)
21. [Arsitektur Editor: ImGuiLayer + Panel](#21-arsitektur-editor-imguilayer--panel)
22. [Input Gating (ImGui vs Game)](#22-input-gating-imgui-vs-game)
23. [Jebakan Umum (Gotchas)](#23-jebakan-umum-gotchas)
24. [Tips Performa](#24-tips-performa)
25. [Referensi](#25-referensi)

---

## 1. Apa itu Dear ImGui

Dear ImGui adalah library UI **immediate mode**. Berbeda dengan UI
**retained mode** (Qt, Tkinter, HTML DOM) di mana kamu membangun pohon
widget sekali lalu memanipulasinya, immediate mode menggambar ulang
seluruh UI **setiap frame**:

```python
# Retained mode: buat sekali, event-driven
button = Button("Klik")
button.onclick = handler

# Immediate mode: ditanya setiap frame, "tampilkan sekarang?"
if imgui.button("Klik"):
    handler()  # True hanya pada frame klik terjadi
```

Konsekuensi praktisnya:

| Immediate mode (ImGui) | Retained mode |
| --- | --- |
| Tidak ada state UI yang perlu disinkronkan | State widget harus di-sync manual |
| Sangat cocok untuk tool/debug/editor | Cocok untuk aplikasi form |
| Butuh game loop 60 FPS terus-menerus | Boros jika idle (redraw tiap frame) |
| Nilai widget = return value tiap frame | Nilai widget = properti objek |

ImGui adalah standar de-facto untuk debug UI di industri game engine
(Unity punya IMGUI serupa, Godot pakai pendekatan mirip untuk tool
internal).

**Paket Python:** [`imgui-bundle`](https://github.com/pthom/imgui_bundle) —
binding Python untuk Dear ImGui + ekstensi (implot, Hello ImGui,
immapp). Inilah yang dipakai plyunit.

---

## 2. Instalasi

Di monorepo ini, plyunit menyediakan extra `imgui`:

```bash
# Sinkronisasi workspace dengan extra imgui (raylib sebagai host OpenGL)
uv sync --package plyunit --extra raylib --extra imgui
```

Ini menginstal:

- `imgui-bundle>=1.92.0` — binding Dear ImGui
- `pyopengl>=3.1.0` — renderer OpenGL dari sisi Python

Untuk project scaffold (`projects/*`), tambahkan extra di `pyproject.toml`:

```toml
dependencies = ["plyunit[raylib,native,imgui]"]
```

> ImGui **membutuhkan konteks OpenGL yang hidup** (window sudah dibuat).
> Itulah mengapa selalu berpasangan dengan host window — di sini: raylib.
> Memanggil fungsi `imgui.*` sebelum context dibuat akan melempar
> `IM_ASSERT ... ImGuiContext is NULL`.

Verifikasi instalasi:

```bash
uv run python -c "from imgui_bundle import imgui; print(imgui.get_version())"
# contoh output: 1.92.9
```

> `import` saja aman tanpa context — assert hanya muncul saat memanggil
> fungsi widget sebelum `create_context`.

---

## 3. Konsep Inti

### 3.1 Siklus frame

Setiap frame ImGui selalu mengikuti pola ini:

```
NewFrame → [widget calls...] → Render → (backend menggambar draw data)
```

Di plyunit semuanya dibungkus method `ImGui.frame(dt)`:

```
backend.new_frame(dt)   # NewFrame + feed input raylib → ImGuiIO
  → callback draw user  # di sinilah semua kode widget berada
backend.render()        # Render + OpenGL draw
```

### 3.2 Context

Context adalah "otak" ImGui (state global semua window/widget):

```python
ctx = imgui.create_context()
imgui.set_current_context(ctx)
# ... aplikasi berjalan ...
imgui.destroy_context(ctx)
```

Di plyunit, `ImGuiBackend.setup()` melakukan ini otomatis (plus warmup 2
frame agar font atlas ter-upload — mencegah frame pertama hitam).

### 3.3 IO (ImGuiIO)

`imgui.get_io()` adalah pusat data per-frame: ukuran layar, delta time,
input mouse/keyboard, konfigurasi (`.ini_filename`), dan statistik
(`.framerate`):

```python
io = imgui.get_io()
imgui.text(f"FPS: {io.framerate:.1f}")
```

### 3.4 Pola return value Python (PENTING)

Di C++, ImGui menulis hasil lewat pointer. Di Python imgui-bundle
mengembalikannya sebagai **tuple `(changed, value)`**:

```python
# checkbox -> (berubah?, nilai_baru)
changed, checked = imgui.checkbox("Aktif", checked)
if changed:
    print("nilai baru:", checked)

# drag_float -> (berubah?, nilai_baru)
changed, speed = imgui.drag_float("Speed", speed, 0.1)

# button -> bool saja (tidak punya nilai)
if imgui.button("Reset"):
    speed = 1.0
```

**Widget ber-state mengembalikan nilai, widget aksi mengembalikan bool.**
State asli variabel Python-mu tidak berubah — kamu harus menulis kembali
nilainya sendiri.

### 3.5 Begin/End pairing

Setiap `begin_*` harus punya `end_*` di jalur eksekusi yang sama:

| Begin | End |
| --- | --- |
| `imgui.begin(name)` | `imgui.end()` |
| `imgui.begin_child(id)` | `imgui.end_child()` |
| `imgui.begin_menu_bar()` | `imgui.end_menu_bar()` |
| `imgui.begin_main_menu_bar()` | `imgui.end_main_menu_bar()` |
| `imgui.begin_menu(label)` | `imgui.end_menu()` |
| `imgui.begin_tab_bar(id)` | `imgui.end_tab_bar()` |
| `imgui.begin_tab_item(label)` | `imgui.end_tab_item()` |
| `imgui.begin_table(id, n)` | `imgui.end_table()` |
| `imgui.begin_popup(id)` | `imgui.end_popup()` |
| `imgui.begin_tooltip()` | `imgui.end_tooltip()` |
| `imgui.begin_group()` | `imgui.end_group()` |
| `imgui.tree_node_ex(label)` (jika True) | `imgui.tree_pop()` |

Ketidakcocokan memicu `IM_ASSERT "Missing End()"` di frame berikutnya —
error runtime yang menghentikan aplikasi. **Waspadai pasangan
`begin_main_menu_bar` ↔ `end_main_menu_bar`** (bukan `end_menu_bar`!),
ini jebakan paling umum — lihat [Gotchas](#23-jebakan-umum-gotchas).

---

## 4. Aplikasi Minimal dengan plyunit

Tiga langkah: **aktifkan → daftarkan callback → panggil `frame(dt)`**.

### Langkah 1 — aktifkan lewat config

```python
import plyunit as pu

app = pu.init(
    MyApp(),
    pu.AppConfig(
        title="ImGui Minimal",
        window_width=960,
        window_height=600,
        imgui=pu.ImGuiConfig(
            enabled=True,  # bootstrap membangun service @ImGui
            dark_style=True,
            no_ini=True,  # jangan tulis imgui.ini
        ),
    ),
)
```

Saat `pu.init` berjalan dengan `imgui.enabled=True`:
`build_imgui_service` → registry → `on_attach` membuat context ImGui.
Service bisa dicari dengan query `@ImGui`.

### Langkah 2 — daftarkan callback draw

```python
from imgui_bundle import imgui


class MyApp(pu.App):
    def on_load(self) -> None:
        self._counter = 0
        ui = self.one("@ImGui", scope="global")
        ui.add_draw(self._draw_ui)  # bisa banyak callback

    def _draw_ui(self) -> None:
        imgui.begin("Debug")
        imgui.text(f"FPS: {imgui.get_io().framerate:.1f}")
        if imgui.button("Increment"):
            self._counter += 1
        imgui.same_line()
        imgui.text(f"count = {self._counter}")
        imgui.end()
```

### Langkah 3 — panggil `frame(dt)` di posisi yang benar

```python
def fixed_update(self, dt: float, step: int) -> None:
    self.scene_manager.update(dt)
    self.scene_manager.apply_pending()


def update(self, dt: float) -> None:
    self.renderer.reset_frame()
    self.window.begin_drawing()
    self.window.clear_background(self.config.background_color)
    self.scene_manager.render(self.renderer)
    self.renderer.flush_all()  # game dulu...
    self.one("@ImGui").frame(dt)  # ...lalu ImGui DI ATASNYA
    self.window.end_drawing()  # akhiri drawing block
```

Aturan posisinya: **setelah `flush_all()`, sebelum `end_drawing()`** —
agar UI tergambar di atas game tapi masih di dalam blok gambar raylib.

---

## 5. Window

Window adalah wadah semua widget. Nama window = judulnya = ID-nya.

```python
imgui.begin("Panel Saya")
imgui.text("Isi window")
imgui.end()
```

### Window dengan tombol close (X)

Return pertama = "window masih terbuka?":

```python
opened, _ = imgui.begin("Tools", True)  # True = tampilkan tombol X
if opened:
    imgui.text("Isi...")
    imgui.end()  # end() HANYA jika masih terbuka
# jika opened == False, window ditutup lewat tombol X — jangan panggil end()
```

### Flags window

```python
flags = imgui.WindowFlags_
imgui.begin(
    "Stats",
    flags=int(
        flags.always_auto_resize  # ukuran mengikuti isi
        | flags.no_collapse  # larang collapse
        | flags.no_resize
    ),
)
```

Flags yang sering dipakai: `always_auto_resize`, `no_collapse`,
`no_resize`, `no_move`, `no_title_bar`, `no_scrollbar`, `horizontal_scrollbar`.

### Posisi dan ukuran awal

Dipanggil **sebelum** `begin` untuk window yang sama:

```python
imgui.set_next_window_pos(imgui.ImVec2(20, 20), cond=int(imgui.Cond_.first_use_ever))
imgui.set_next_window_size(imgui.ImVec2(300, 200), cond=int(imgui.Cond_.first_use_ever))
imgui.begin("Dok kiri")
...
imgui.end()
```

`Cond_.first_use_ever` = hanya frame pertama (user masih bisa memindahkan
window bebas setelahnya). `Cond_.always` = paksa setiap frame (window
terkunci).

### Child window

Region scrollable/di-bawah-header di dalam window induk:

```python
imgui.begin("Parent")
imgui.text("Header")
if imgui.begin_child("list", imgui.ImVec2(0, 150)):
    for i in range(100):
        imgui.text(f"item {i}")
imgui.end_child()
imgui.end()
```

Ukuran `(0, 150)` berarti "lebar selebar sisa parent, tinggi 150px".

---

## 6. Teks dan Label

```python
imgui.text("Teks biasa")
imgui.text(f"Format: {3.14159:.2f}")  # f-string Python, bukan printf
imgui.text_colored(imgui.ImVec4(1.0, 0.4, 0.4, 1.0), "Teks merah")
imgui.bullet_text("Item dengan bullet")
```

> Dear ImGui 1.92: `imgui.text()` menerima string final — format dilakukan
> lewat f-string Python, bukan `%s` ala printf.

Pemisah dan spasi:

```python
imgui.separator()  # garis horizontal
imgui.spacing()  # satu baris kosong
imgui.new_line()  # pindah baris (setelah same_line)
```

---

## 7. Tombol dan Toggle

```python
if imgui.button("Klik Aku"):  # ukuran normal
    do_something()

if imgui.small_button("kecil"):  # pas isi label, tanpa padding
    do_something()

if imgui.arrow_button("panah_kiri", imgui.Dir.left):
    go_back()

changed, enabled = imgui.checkbox("Enable AI", enabled)

if imgui.radio_button("Mudah", difficulty == 0):
    difficulty = 0
imgui.same_line()
if imgui.radio_button("Sulit", difficulty == 1):
    difficulty = 1
```

Pola radio button: parameter kedua = "apakah opsi ini yang aktif"; saat
`True` ImGui menggambar lingkaran terisi. Klik mengembalikan `True` hanya
pada opsi yang diklik.

---

## 8. Input Nilai (drag, slider, input)

### Drag (kotak nilai yang bisa ditarik dengan mouse)

```python
changed, speed = imgui.drag_float("Speed", speed, 0.1)  # step 0.1
changed, pos = imgui.drag_float2("Posisi", pos, 1.0)  # (x, y)
changed, scale = imgui.drag_float3("Scale", scale, 0.01)  # (x, y, z)
changed, bounds = imgui.drag_float(
    "Clamped", bounds, 1.0, v_min=0.0, v_max=100.0, format="%.0f"
)
changed, count = imgui.drag_int("Count", count, 1)
```

> **PERHATIAN (diverifikasi pyrefly + runtime):** `drag_float2/3/4`
> parameter `v` bertipe `list[float]` — **bukan tuple**. Kirim list:
> `imgui.drag_float2("Pos", [p.x, p.y])`. Tuple diterima secara dinamis
> oleh binding, tapi ketikannya salah dan pyrefly menolak.

### Slider

```python
changed, volume = imgui.slider_float("Volume", volume, 0.0, 1.0)
changed, gamma = imgui.slider_float("Gamma", gamma, 0.5, 3.0, "%.2f")
changed, size = imgui.slider_int("Ukuran", size, 8, 72)
changed, rgba = imgui.slider_float2("UV", uv, 0.0, 1.0)  # list juga!
```

### Input numerik manual

```python
changed, jumlah = imgui.input_int("Jumlah", jumlah, step=1, step_fast=10)
```

### Vertical slider

```python
changed, gain = imgui.v_slider_float("gain", imgui.ImVec2(30, 160), gain, 0.0, 1.0)
```

### Pola update yang benar

```python
# variabel state di Python (mis. atribut self._speed)
changed, self._speed = imgui.drag_float("Speed", self._speed, 0.1)
```

Tulis balik langsung ke variabel — satu baris, tidak perlu `if changed`
kecuali ada efek samping tambahan:

```python
changed, value = imgui.slider_float("Value", self._value, 0.0, 1.0)
if changed:
    self._value = value
    self._apply_value(value)  # efek samping hanya saat berubah
```

---

## 9. Input Teks

```python
changed, name = imgui.input_text("Nama", self._name)
if changed:
    self._name = name

# teks yang dikembalikan SELALU string baru — tulis balik manual
changed, query = imgui.input_text("Cari", self._query)
if changed:
    self._query = query
    self._run_search(query)
```

Password field via flags:

```python
changed, password = imgui.input_text(
    "Password",
    self._password,
    flags=int(imgui.InputTextFlags_.password),
)
```

Memberi fokus keyboard otomatis saat window muncul:

```python
if imgui.is_window_appearing():
    imgui.set_keyboard_focus_here()
imgui.input_text("##cari", self._query)
```

> Label dengan prefiks `##` disembunyikan — lihat [§20](#20-id-dan-aturan-label).

---

## 10. Pilihan (combo, list, selectable)

### Combo (dropdown)

```python
ITEMS = ["Sword", "Bow", "Staff"]
changed, idx = imgui.combo("Senjata", self._weapon_idx, ITEMS)
if changed:
    self._weapon_idx = idx
    self._weapon = ITEMS[idx]
```

### List box

```python
changed, idx = imgui.list_box("Level", self._level_idx, ["1", "2", "3"])
```

> Nama fungsinya `list_box` (dengan underscore), **bukan** `listbox`.

### Selectable (baris yang bisa diklik — basis Hierarchy/Inspector)

```python
clicked, _selected = imgui.selectable("Musuh Goblin", self._sel_goblin)
if clicked:
    self._sel_goblin = not self._sel_goblin
```

Highlight aktif dikendalikan parameter kedua (kamu yang mengelola state
seleksinya), klik terdeteksi dari return pertama.

---

## 11. Tree dan Header

### Tree node

```python
flags = imgui.TreeNodeFlags_
opened = imgui.tree_node_ex("Scene Root", int(flags.open_on_arrow | flags.default_open))
if opened:  # tree_pop HANYA jika opened
    imgui.text("anak level 1")
    opened2 = imgui.tree_node_ex("Child A", int(flags.open_on_arrow))
    if opened2:
        imgui.text("cucu")
        imgui.tree_pop()
    imgui.tree_pop()
```

Flags penting: `open_on_arrow` (buka hanya via panah, bukan seluruh baris —
sangat disarankan untuk tree editor), `default_open`, `selected`
(highlight baris), `leaf` (tanpa panah, bukan folder), `span_full_width`
(highlight selebar window).

### Collapsing header

```python
if imgui.collapsing_header("Transform", int(imgui.TreeNodeFlags_.default_open)):
    imgui.drag_float2("Posisi", self._pos)
    imgui.drag_float("Rotasi", self._rot)
```

> `collapsing_header` tidak butuh `tree_pop` — hanya return bool.

---

## 12. Tab

```python
if imgui.begin_tab_bar("##tabs"):
    opened, _ = imgui.begin_tab_item("Posisi")
    if opened:
        imgui.drag_float2("P", self._pos)
        imgui.end_tab_item()  # hanya jika opened

    opened, _ = imgui.begin_tab_item("Rotasi")
    if opened:
        imgui.drag_float("R", self._rot)
        imgui.end_tab_item()

    imgui.end_tab_bar()  # selalu (jika begin_tab_bar True)
```

Struktur sama seperti window: `begin_tab_bar` → N × (`begin_tab_item` /
`end_tab_item`) → `end_tab_bar`.

---

## 13. Tabel

```python
TABLE_FLAGS = int(
    imgui.TableFlags_.borders
    | imgui.TableFlags_.row_bg
    | imgui.TableFlags_.sizing_stretch_prop
)

if imgui.begin_table("units", 3, TABLE_FLAGS):
    imgui.table_setup_column("Nama")
    imgui.table_setup_column("Tipe")
    imgui.table_setup_column("Aktif")
    imgui.table_headers_row()

    for unit in self._units:
        imgui.table_next_row()
        imgui.table_next_column()
        imgui.text(unit.name)
        imgui.table_next_column()
        imgui.text(type(unit).__name__)
        imgui.table_next_column()
        imgui.text(str(unit.active))

    imgui.end_table()  # hanya jika begin_table True
```

Alur: `begin_table` → deklarasi kolom → `table_headers_row()` → per baris
`table_next_row()` + `table_next_column()` per sel → `end_table`.

---

## 14. Menu Bar

### Menu bar utama (di atas window)

```python
if imgui.begin_main_menu_bar():
    if imgui.begin_menu("File"):
        clicked, _ = imgui.menu_item("New", "Ctrl+N")
        if clicked:
            self._new()
        clicked, _ = imgui.menu_item("Exit", "Alt+F4")
        if clicked:
            self.quit()
        imgui.end_menu()  # hanya jika begin_menu True
    imgui.end_main_menu_bar()  # <-- end_MAIN_menu_bar, bukan end_menu_bar!
```

### Menu bar di dalam window

```python
imgui.begin("Panel")
if imgui.begin_menu_bar():  # menu bar milik window ini
    if imgui.begin_menu("Aksi"):
        imgui.menu_item("Refresh")
        imgui.end_menu()
    imgui.end_menu_bar()
imgui.text("isi window")
imgui.end()
```

---

## 15. Popup dan Tooltip

### Tooltip sederhana

```python
imgui.button("Simpan")
if imgui.is_item_hovered():
    imgui.set_tooltip("Ctrl+S")
```

### Tooltip custom (bisa berisi widget)

```python
imgui.text("hover aku")
if imgui.is_item_hovered():
    if imgui.begin_tooltip():
        imgui.text("Detail panjang...")
        imgui.text_colored(imgui.ImVec4(0.4, 1.0, 0.4, 1.0), "hijau")
        imgui.end_tooltip()
```

### Popup modal

```python
if imgui.button("Hapus"):
    imgui.open_popup("konfirmasi")

if imgui.begin_popup("konfirmasi"):
    imgui.text("Yakin hapus semua musuh?")
    if imgui.button("Ya"):
        self._delete_all()
        imgui.close_current_popup()
    imgui.same_line()
    if imgui.button("Batal"):
        imgui.close_current_popup()
    imgui.end_popup()
```

> Butuh `imgui.close_current_popup()` untuk menutup — tanpa itu popup
> menetap. (Fungsi ini ada di binding; nama lengkapnya
> `imgui.close_current_popup`.)

### Context menu (klik kanan pada item)

```python
imgui.selectable("item A")
if imgui.begin_popup_context_item():  # popup klik-kanan untuk item terakhir
    imgui.menu_item("Duplikat")
    imgui.menu_item("Hapus")
    imgui.end_popup()
```

---

## 16. Progress Bar dan Plot

### Progress bar

```python
imgui.progress_bar(self._hp / self._hp_max, overlay=f"{self._hp}/{self._hp_max}")
```

`fraction` = 0.0..1.0; `overlay` = teks di tengah bar.

### Plot garis (sparkline)

```python
imgui.plot_lines("FPS history", self._fps_history)  # list/ndarray float
```

`plot_lines` menerima sequence angka (list Python atau ndarray numpy).
Batas skala opsional: `scale_min=0.0, scale_max=120.0`.

---

## 17. Color Picker

```python
changed, rgb = imgui.color_edit3("Tint", self._tint)  # [r, g, b] float 0..1
if changed:
    self._tint = rgb

changed, rgba = imgui.color_edit4("Warna", self._color)  # [r, g, b, a]
if changed:
    self._color = rgba
```

Nilai float 0.0–1.0 per kanal (bukan 0–255). Konversi untuk plyunit
(background_color/tint memakai 0–255):

```python
byte_color = tuple(int(c * 255) for c in self._tint)
```

---

## 18. Layout

### same_line dan spacing

```python
imgui.text("Nama:")
imgui.same_line()
imgui.input_text("##nama", self._name)

imgui.spacing()  # satu baris kosong
imgui.dummy(imgui.ImVec2(0, 10))  # spasi bebas (pixel)
imgui.separator()  # garis pemisah
```

### Lebar kontrol

```python
imgui.push_item_width(120)  # semua kontrol berikut 120px
imgui.drag_float("A", a)
imgui.drag_float("B", b)
imgui.pop_item_width()  # kembalikan seperti semula
```

### Grup (mengunci beberapa widget jadi satu untuk same_line/drag)

```python
imgui.begin_group()
imgui.text("X:")
imgui.same_line()
imgui.drag_float("##x", self._x)
imgui.end_group()
```

### Child window sebagai region scroll

Lihat [§5 Child window](#5-window). Pola klasik editor: tree di child
kiri, inspector di child kanan:

```python
imgui.begin("Layout Editor")
imgui.begin_child("kiri", imgui.ImVec2(200, 0))  # lebar 200, tinggi penuh
self._draw_hierarchy()
imgui.end_child()
imgui.same_line()
imgui.begin_child("kanan", imgui.ImVec2(0, 0))  # sisa lebar
self._draw_inspector()
imgui.end_child()
imgui.end()
```

---

## 19. Styling

### Tema bawaan

```python
imgui.style_colors_dark()  # tema gelap (default plyunit: dark_style=True)
imgui.style_colors_light()  # tema terang (dark_style=False)
```

Di plyunit, ini diatur lewat `pu.ImGuiConfig(dark_style=...)`.

### Warna per-elemen (push/pop)

```python
imgui.push_style_color(int(imgui.Col_.button), 0xFF2020E0)  # RGBA little-endian
imgui.button("Tombol Merah")
imgui.pop_style_color()  # pop 1 warna

imgui.push_style_color(int(imgui.Col_.text), 0xFF30D030)
imgui.text("teks hijau")
imgui.pop_style_color()
```

> `push_style_color` menerima warna sebagai **int packed RGBA** (format
> `0xAABBGGRR` little-endian: byte terakhir = merah). Untuk warna dinamis
> dari float, pakai helper:
>
> ```python
> def to_packed_rgba(r: float, g: float, b: float, a: float = 1.0) -> int:
>     return (int(a * 255) << 24) | (int(b * 255) << 16) | (int(g * 255) << 8) | int(r * 255)
> ```

### Variabel gaya (padding, rounding)

```python
imgui.push_style_var(int(imgui.StyleVar_.frame_rounding), 6.0)  # sudut membulat
imgui.button("Rounded")
imgui.pop_style_var()

imgui.push_style_var(int(imgui.StyleVar_.alpha), 0.6)  # transparansi global
imgui.text("setengah pudar")
imgui.pop_style_var()
```

Aturan: setiap `push_*` harus ada `pop_*` — seimbang dalam frame yang
sama. `pop_style_color(3)` / `pop_style_var(3)` bisa mempop sekaligus.

### Window alpha global

```python
imgui.push_style_var(int(imgui.StyleVar_.alpha), 0.85)  # seluruh window 85%
imgui.begin("Overlay")
...
imgui.end()
imgui.pop_style_var()
```

---

## 20. ID dan Aturan Label

ImGui mengidentifikasi widget dari **string ID**-nya. Dua widget dengan
label sama di window yang sama = konflik ID (state kacau, assert
"ID collision"). Solusi: suffix unik setelah `##`:

```python
imgui.button("Hapus##item1")  # tampil sebagai "Hapus", ID = "Hapus##item1"
imgui.button("Hapus##item2")  # tampil sebagai "Hapus", ID berbeda
```

- `##suffix` → suffix **tidak ditampilkan** (untuk widget tanpa label
  terlihat, mis. `input_text("##cari", ...)`)
- `###section` → teks sebelum `###` bisa berubah dinamis, ID tetap bagian
  setelahnya (untuk window yang berganti judul)

### Scope ID untuk loop

```python
for unit in units:
    imgui.push_id(str(id(unit)))  # scope unik per iterasi
    imgui.drag_float2("Posisi", unit.pos)  # "Posisi" aman diulang
    imgui.pop_id()
```

Pola ini dipakai di Hierarchy panel simple-editor:
`label = f"{node.name}##{id(node)}"` — nama boleh kembar, ID selalu unik.

---

## 21. Arsitektur Editor: Shell + Context + Layer

Saat UI tumbuh besar, taruh semua `imgui.*` call dalam satu callback jadi
tidak terkelola. `projects/ply-editor/` adalah **base aplikasi editor**
(tanpa fitur domain — Anda mengisinya sendiri) yang memisahkan **tiga
peran**; dependensi mengalir satu arah: **UI → Context → model Anda**.

```
EditorApp (main.py)        — siklus hidup engine: window, scene, render
├── AppContext (context.py) — STATE  : settings, history, viewport, status,
│                                     layout + intent Anda
├── ImGuiLayer (layer.py)   — BRIDGE : service @ImGui (frame, capture, callback)
└── EditorShell (shell.py)  — UI     : dock layout, element, hotkey
```

```
scripts/
├── context.py     AppContext — pusat state + intent        [isi sendiri]
├── shell.py       EditorShell — layout, daftar element, hotkey
├── layer.py       ImGuiLayer — jembatan tipis ke service @ImGui
├── panel.py       Element — base class UI (docked / floating)
├── layout.py      DockLayout — tata letak IDE tetap + splitter
├── viewport.py    Viewport — matematika kamera pan/zoom
├── commands.py    CommandStack + CallableCommand — undo/redo
├── settings.py    EditorSettings — .ryeditor/editor.json
├── dialogs.py     dialog file native (tkinter, aman headless)
└── panels/        MainMenuBar, Toolbar, StatusBar, PlaceholderPanel,
                   ViewportPanel + panel debug floating (Stats, Demo)
```

### Prinsip desainnya

1. **`Element`** (base class) — panel = objek biasa, **bukan** unit:
   tidak masuk scene tree, tidak terdaftar di registry. Punya `name`,
   `visible`, `toggle()`, hook `on_open()`/`on_close()`, dan abstrak
   `draw()`. Element **docked** digambar shell lewat `draw_window(rect)`
   (yang membungkus `imgui.begin/end` untuknya); element **floating**
   (`floating=True`) mengelola window-nya sendiri:

   ```python
   class Element(ABC):
       def draw_window(self, rect, *, transparent=False, padding=True) -> None:
           if not self.visible or self.floating:
               return
           if DockLayout.begin_fixed(
               self.name, rect, transparent=transparent, padding=padding
           ):
               self.draw()
           imgui.end()

       @abstractmethod
       def draw(self) -> None: ...  # konten saja (docked)
   ```

2. **`AppContext`** — satu-satunya saluran komunikasi antar element:
   state (`settings`, `history`, `viewport`, `status`) **dan** intent
   (`undo`, `redo`, `set_status`, plus intent Anda: `new_document`,
   `save_document`, …). Menu, toolbar, dan hotkey memanggil intent yang
   sama — tidak ada logika yang terduplikasi.

3. **`EditorShell`** — satu-satunya objek yang tahu tata letak: menghitung
   `DockLayout` per frame (disimpan ke `context.layout` agar semua panel
   berbagi satu geometri), menggambar menu → toolbar → status → sidebar →
   viewport → splitter → window debug, menangani hotkey global, dan
   mendaftarkan **satu** callback ke layer:

   ```python
   def draw(self) -> None:
       self._handle_hotkeys()
       self.menu.draw()
       left, center, right = self.layout.compute()
       self.toolbar.draw_window(self.layout.toolbar_rect())
       ...
       self.viewport.draw_window(
           self.layout.viewport_rect, transparent=True, padding=False
       )
   ```

4. **`ImGuiLayer`** — sengaja tipis: resolve service `@ImGui`, teruskan
   callback, sediakan `frame(dt)` + `want_capture_mouse/keyboard()`.
   Ia tidak tahu apa-apa soal panel.

5. **Infrastruktur bebas ImGui**: `commands.py` (undo/redo),
   `viewport.py` (kamera), `settings.py`, dan bagian model Anda bisa
   diuji headless — tanpa window sama sekali.

6. **`ViewportPanel`** — contoh seam tengah: window transparan (render
   raylib di belakangnya tetap terlihat), kamera dari `context.viewport`,
   input pan/zoom, dan gambar lewat ImGui draw list. Ganti isinya dengan
   kanvas Anda.

### Panel baru dalam 10 baris

```python
from imgui_bundle import imgui
from scripts.panel import Element


class HelpPanel(Element):
    def __init__(self) -> None:
        super().__init__("Help", visible=False, floating=True)

    def draw(self) -> None:
        expanded, _ = imgui.begin("Help")
        if expanded:
            imgui.bullet_text("Tulis konten panel Anda di sini.")
            imgui.bullet_text("Ctrl+Z undo, Ctrl+Y redo lewat context.history.")
        imgui.end()
```

Daftarkan di `EditorShell.__init__` (docked: gambar lewat
`draw_window(rect)`) atau ke `debug_panels` agar muncul di
View → Debug sebagai window floating — lihat
`scripts/panels/placeholder_panel.py` (docked) dan
`scripts/panels/demo_panel.py` (floating) sebagai contoh paling kecil.

---

## 22. Input Gating (ImGui vs Game)

Tanpa gerbang, klik di UI juga mengenai game (klik "Pause" sekaligus
menembak player). Cek capture **sebelum** memproses input game:

```python
def fixed_update(self, dt: float, step: int) -> None:
    ui = self.one_or_none("@ImGui", scope="global")
    if ui is not None and ui.want_capture_keyboard():
        return  # user sedang mengetik di text field
    if ui is not None and ui.want_capture_mouse():
        return  # kursor di atas window ImGui
    # ... input game aman diproses ...
    self.scene_manager.update(dt)
    self.scene_manager.apply_pending()
```

Di simple-editor, gerbang ini dibungkus `ImGuiLayer`:

```python
if self.editor.want_capture_keyboard():
    return
if self.editor.context.paused:  # checkbox "Pause simulation"
    return
```

> `want_capture_mouse()`/`want_capture_keyboard()` hanya valid **di dalam
> frame ImGui yang sedang berjalan** (NewFrame sudah dipanggil). Di luar
> itu (mis. sebelum `frame(dt)` pertama) nilainya dari frame sebelumnya —
> untuk gating fixed_update 60Hz hal ini praktis cukup akurat.

---

## 23. Jebakan Umum (Gotchas)

Semua item di bawah ini adalah temuan nyata saat membangun editor ini.

| # | Gejala | Penyebab & Solusi |
| --- | --- | --- |
| 1 | `IM_ASSERT "Missing End()" — In window '##MainMenuBar'` | `begin_main_menu_bar()` dipasangkan dengan `end_menu_bar()`. Pasangan yang benar: **`end_main_menu_bar()`**. |
| 2 | `IM_ASSERT ... ImGuiContext is NULL` | Fungsi `imgui.*` dipanggil sebelum context dibuat. Di plyunit: service `@ImGui` hanya dibangun jika `imgui.enabled=True`, dan `add_draw`/`frame` harus dipanggil setelahnya (setelah `pu.init`, di `on_load`). |
| 3 | Pyrefly: `tuple[Unknown, Unknown] is not assignable to list[float]` | `drag_float2/3/4`, `slider_float2`, `color_edit3` minta **list**. Kirim `[x, y]`, bukan `(x, y)`. |
| 4 | `AttributeError: 'TransformState' object has no attribute 'position'` | Transform plyunit: lokal = `node.transform.local.position`, setter = `transform.set_position(x, y)`. Store SoA di-mirror balik oleh `sync()` tiap frame — baca `.local` selalu segar. |
| 5 | UI tidak muncul (blank) | Tiga syarat: `enabled=True` di config, `add_draw(cb)` dipanggil, `frame(dt)` dipanggil di `update` **setelah `flush_all` sebelum `end_drawing`**. |
| 6 | UI tertutup game | Urutan salah. Benar: `flush_all()` → `ImGui.frame(dt)` → `end_drawing()`. |
| 7 | Klik UI menggerakkan player | Tidak ada input gating — lihat [§22](#22-input-gating-imgui-vs-game). |
| 8 | Muncul file `imgui.ini` di root project | Set `no_ini=True` (`pu.ImGuiConfig(no_ini=True)`) — atau `io.set_ini_filename("")`. |
| 9 | `scene_manager.current` = `None` padahal sudah `push()` | Push scene bersifat deferred sampai `apply_pending()`. Panel harus menangani `current is None` dengan tenang ("No active scene"). |
| 10 | Widget loop saling menimpa state / "ID collision" | Label kembar dalam satu window. Pakai suffix `##{id}` atau `push_id`/`pop_id` — lihat [§20](#20-id-dan-aturan-label). |
| 11 | Checkbox/radio tidak berubah | Lupa menulis balik return value: `changed, v = imgui.checkbox("X", v)` — `v` harus di-assign kembali ke state-mu. |
| 12 | `listbox` tidak ada | Namanya `list_box` (underscore). |
| 13 | Enum tidak ada: `ImGuiTreeNodeFlags_` | Nama enum di binding ini **tanpa** prefiks `ImGui`: `imgui.TreeNodeFlags_`, `imgui.WindowFlags_`, `imgui.TableFlags_`, `imgui.Col_`, `imgui.StyleVar_`, `imgui.Cond_`, `imgui.InputTextFlags_`. |
| 14 | Lag spike frame pertama setelah UI muncul | Font atlas ter-upload saat itu. Backend plyunit sudah melakukan warmup 2 frame di `setup()` — jangan buat context ImGui sendiri di luar service. |

---

## 24. Tips Performa

1. **Satu callback, banyak panel** — seperti `ImGuiLayer._draw_panels`:
   tidak ada overhead per-panel pada service; panel hidden cukup di-skip
   (`if panel.visible`).
2. **Jangan alokasi di dalam draw loop** bila bisa di-cache — f-string
   untuk teks statis (`imgui.text(f"v{VERSION}")`) dievaluasi tiap frame.
   Simpan sebagai konstanta.
3. **`push_id` dengan `str(id(obj))`** lebih murah daripada membangun
   label unik kompleks per node per frame saat tree besar.
4. **Batasi `traverse_preorder()` untuk hierarki raksasa** — panel
   Hierarchy memanggilnya tiap frame; untuk ribuan unit, pertimbangkan
   cache yang di-refresh saat tree berubah.
5. **`plot_lines` dengan ndarray numpy** lebih cepat daripada list Python
   (langsung dikonsumsi di C tanpa boxing).
6. **`no_ini=True` untuk tool internal** — menghemat I/O disk saat
   shutdown dan mencegah file sampah.
7. Matikan panel yang tidak dipakai (menu View) — widget tidak digambar,
   biaya mendekati nol.

---

## 25. Referensi

- **Demo window resmi** — cara terbaik belajar semua widget:
  `imgui.show_demo_window()` (lihat `ply_editor/ui/panels/` dan
  jalankan `uv run python projects/ply-editor/main.py` lalu buka menu
  View → Debug → Dear ImGui Demo).
- Dokumentasi Dear ImGui: <https://github.com/ocornut/imgui/blob/master/docs/FAQ.md>
- imgui-bundle (binding Python): <https://github.com/pthom/imgui_bundle>
- Dokumentasi plyunit ImGui: `docs/en/imgui.md` (EN) / `docs/id/imgui.md` (ID)
- Contoh engine: `examples/example_imgui.py` —
  `uv run python examples/example_imgui.py`
- Urutan eksekusi frame: `docs/en/frame-execution-order.md`
- Kode sumber tutorial ini (editor lengkap): `projects/ply-editor/`

---

## Lampiran A: Cheat Sheet Cepat

```python
from imgui_bundle import imgui

# --- window -----------------------------------------------------------
imgui.begin("Nama")  # buka window
imgui.end()  # tutup window
opened, _ = imgui.begin("X", True)  # dengan tombol close
imgui.begin_child("id", imgui.ImVec2(0, 150))
imgui.end_child()

# --- teks -------------------------------------------------------------
imgui.text("halo")
imgui.bullet_text("item")
imgui.text_colored(imgui.ImVec4(1, 0, 0, 1), "merah")
imgui.separator()
imgui.spacing()
imgui.same_line()

# --- interaksi --------------------------------------------------------
if imgui.button("OK"):
    ...
changed, v = imgui.checkbox("Aktif", v)
changed, f = imgui.drag_float("X", f, 0.1)
changed, p = imgui.drag_float2("Pos", [x, y])  # LIST, bukan tuple!
changed, s = imgui.slider_float("S", s, 0.0, 1.0)
changed, t = imgui.input_text("Nama", t)
changed, i = imgui.combo("Pilih", i, ["a", "b"])
clicked, _ = imgui.selectable("Baris", selected)

# --- struktur ---------------------------------------------------------
if imgui.collapsing_header("Header"):
    ...
if imgui.tree_node_ex("Node", flags):
    ...
    imgui.tree_pop()
if imgui.begin_tab_bar("##tb"):
    ...
    imgui.end_tab_bar()
if imgui.begin_table("t", 3, flags):
    ...
    imgui.end_table()
if imgui.begin_main_menu_bar():
    ...
    imgui.end_main_menu_bar()

# --- overlay ----------------------------------------------------------
imgui.progress_bar(0.5, overlay="50%")
imgui.plot_lines("FPS", data)
if imgui.is_item_hovered():
    imgui.set_tooltip("info")

# --- styling ----------------------------------------------------------
imgui.push_style_color(int(imgui.Col_.button), 0xFF2020E0)
imgui.pop_style_color()
imgui.push_style_var(int(imgui.StyleVar_.alpha), 0.8)
imgui.pop_style_var()
imgui.push_item_width(120)
imgui.pop_item_width()

# --- plyunit integration ---------------------------------------------
# pu.AppConfig(imgui=pu.ImGuiConfig(enabled=True, no_ini=True))
# ui = self.one("@ImGui", scope="global")
# ui.add_draw(cb)                    # daftar panel
# ui.frame(dt)                       # di update(), setelah flush_all()
# ui.want_capture_mouse() / want_capture_keyboard()
```

## Lampiran B: Checklist Integrasi plyunit

- [ ] `pyproject.toml` project memuat `plyunit[raylib,imgui]`
- [ ] `pu.AppConfig(imgui=pu.ImGuiConfig(enabled=True, no_ini=True))`
- [ ] `ui = self.one("@ImGui", scope="global")` di `on_load`
- [ ] `ui.add_draw(self._draw_ui)` terdaftar sekali
- [ ] `ui.frame(dt)` dipanggil di `update` setelah `flush_all()`
      sebelum `end_drawing()`
- [ ] Input game digerbangi `want_capture_mouse/keyboard`
- [ ] Panel menangani `scene_manager.current is None` (scene deferred)
- [ ] Semua `begin_*` punya `end_*` berpasangan tepat
- [ ] Label loop unik via `##{id}` atau `push_id`
- [ ] `drag_float2/3/4` menerima list, bukan tuple
