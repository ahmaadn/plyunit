"""Panel: properti aset gambar dan spritesheet.

Panel ini menempati sidebar kanan saat tab yang aktif berisi dokumen aset. Isinya
mengikuti tipe aset:

* **image** - Asset ID, nama tampilan, toolbar tampilan, dan tombol untuk
  menjadikannya spritesheet.
* **spritesheet** - tambahan pengaturan grid (ukuran, offset, spacing, margin,
  snap) beserta daftar region (pilih, rename, hapus).

Grid di sini murni alat bantu seleksi: mengubahnya tidak pernah membuat atau
menggeser region yang sudah ada. Region dibuat dengan mengklik petak di kanvas.

Aksi yang berisiko (ganti Asset ID, kembali ke image, hapus region) selalu
meminta konfirmasi lewat satu modal yang sama.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import TYPE_CHECKING, Final

from imgui_bundle import imgui

from scripts.app import events
from scripts.state.ui import StatusType
from scripts.ui.panel import Panel

if TYPE_CHECKING:
    from scripts.state.documents.asset_document import ImageDocument

logger = logging.getLogger(__name__)

LABEL_COLUMN_EM: Final[float] = 6.0
REGION_LIST_MAX_HEIGHT: Final[float] = 240.0
CONFIRM_BUTTON_WIDTH: Final[float] = 110.0
CONFIRM_WRAP_EM: Final[float] = 24.0
COLOR_ERROR: Final = imgui.ImVec4(0.90, 0.35, 0.35, 1.0)

# (label, field X, field Y, nilai minimum)
GRID_FIELDS: Final[tuple[tuple[str, str, str, int], ...]] = (
    ("Cell size", "cell_width", "cell_height", 1),
    ("Offset", "offset_x", "offset_y", 0),
    ("Spacing", "spacing_x", "spacing_y", 0),
    ("Margin", "margin_x", "margin_y", 0),
)


@dataclass(frozen=True)
class _ConfirmRequest:
    """Permintaan konfirmasi yang ditampilkan sebagai modal."""

    title: str
    message: str
    confirm_label: str
    on_confirm: Callable[[], None]


class AssetProperties(Panel):
    """Properti dokumen aset yang sedang dibuka.

    State sementara (teks input, rename, konfirmasi, status) di-reset otomatis
    setiap kali dokumen aktif berganti, sehingga tidak bocor antar tab.

    Attributes:
        status: Pesan hasil aksi terakhir; kosong bila tidak ada.
    """

    def __init__(self) -> None:
        self.status: str = ""
        self._bound_doc: ImageDocument | None = None
        self._reset_state(None)

    @property
    def document(self) -> ImageDocument:
        # pyrefly: ignore[bad-return]
        return self.ctx.workspace.active

    # ------------------------------------------------------------------ #
    # State
    # ------------------------------------------------------------------ #
    def _reset_state(self, doc: ImageDocument | None) -> None:
        """Bersihkan semua state sementara dan ikat panel ke ``doc``."""
        self.status = ""
        self._bound_doc = doc

        self._id_text: str = doc.asset_id if doc is not None else ""
        self._name_text: str = doc.title if doc is not None else ""
        self._name_editing: bool = False

        self._rename_index: int = -1
        self._rename_text: str = ""
        self._rename_focus: bool = False

        self._confirm: _ConfirmRequest | None = None
        self._open_confirm: bool = False

        self._last_selected: int = -2
        self._scroll_pending: bool = False

    def _notify(self) -> None:
        self.bus.publish(events.ASSET_CHANGED)

    def _select_region(self, index: int) -> None:
        """Ubah region terpilih lalu beri tahu pemilik panel (mis. kanvas)."""
        self.bus.publish(events.REGION_SELECTED, index)

    def _ask_confirm(
        self,
        title: str,
        message: str,
        confirm_label: str,
        action: Callable[[], None],
    ) -> None:
        """Minta konfirmasi; ``action`` dijalankan hanya bila pengguna setuju."""
        self._confirm = _ConfirmRequest(title, message, confirm_label, action)
        self._open_confirm = True

    def draw(self) -> None:
        """Gambar seluruh panel properti."""
        # pyrefly: ignore[bad-assignment]
        doc = self.document
        if doc is not self._bound_doc:
            self._reset_state(doc)

        if doc is None:
            imgui.text_disabled("No image or spritesheet is open.")
            return

        self._draw_header(doc)
        self._draw_type_switch(doc)

        if doc.is_spritesheet:
            self._draw_grid(doc)
            self._draw_region_list(doc)

        self._draw_status()
        self._draw_confirm_popup()

    def _draw_header(self, doc: ImageDocument) -> None:
        """File name, Asset ID / Name form, and view toolbar."""
        style = imgui.get_style()
        assets = self.ctx.one("@Assets")

        imgui.text(doc.image_path.name)
        if doc.is_spritesheet:
            imgui.text_disabled(f"Spritesheet - {len(doc.regions)} region(s)")
        else:
            imgui.text_disabled("Standalone image")

        imgui.separator_text("Asset")

        new_id = self._id_text.strip()
        id_error = ""
        if new_id != doc.asset_id:
            if not new_id:
                id_error = "Asset ID cannot be empty."
            elif assets.is_asset_id_exists(new_id):
                id_error = "This Asset ID is already in use."
        can_apply = new_id != doc.asset_id and not id_error
        apply_clicked = False

        if imgui.begin_table("##asset_form", 2):
            imgui.table_setup_column(
                "##label",
                int(imgui.TableColumnFlags_.width_fixed),
                imgui.get_font_size() * LABEL_COLUMN_EM,
            )
            imgui.table_setup_column(
                "##value", int(imgui.TableColumnFlags_.width_stretch)
            )

            # Asset ID. Teks disimpan di panel agar tidak hilang saat tombol
            # Apply diklik (input kehilangan fokus sebelum klik terdaftar).
            imgui.table_next_row()
            imgui.table_next_column()
            imgui.align_text_to_frame_padding()
            imgui.text("Asset ID")
            imgui.table_next_column()
            apply_width = imgui.calc_text_size("Apply").x + style.frame_padding.x * 2
            imgui.set_next_item_width(-(apply_width + style.item_spacing.x))
            _, self._id_text = imgui.input_text("##asset_id", self._id_text)
            imgui.same_line()
            imgui.begin_disabled(not can_apply)
            apply_clicked = imgui.button("Apply")
            imgui.end_disabled()

            if id_error:
                imgui.table_next_row()
                imgui.table_next_column()
                imgui.table_next_column()
                imgui.text_colored(COLOR_ERROR, id_error)

            # Display name. Diterapkan saat Enter atau saat fokus berpindah.
            imgui.table_next_row()
            imgui.table_next_column()
            imgui.align_text_to_frame_padding()
            imgui.text("Name")
            imgui.table_next_column()
            if not self._name_editing:
                self._name_text = doc.title
            imgui.set_next_item_width(-1)
            _, self._name_text = imgui.input_text("##display_name", self._name_text)
            self._name_editing = imgui.is_item_active()
            if imgui.is_item_deactivated_after_edit():
                if doc.set_display_name(self._name_text.strip()):
                    self._notify()

            imgui.end_table()

        if apply_clicked:
            self._ask_confirm(
                "Change Asset ID",
                f"Change the Asset ID from '{doc.asset_id}' to '{new_id}'?\n"
                "Anything that references the old ID may be affected.",
                "Change",
                partial(self._change_asset_id, doc, new_id),
            )

        if imgui.button("Fit"):
            self.bus.publish(events.ASSET_FIT_REQUESTED)
        if imgui.is_item_hovered():
            imgui.set_tooltip("Fit the whole image in the viewport")
        imgui.same_line()
        if imgui.button("1:1"):
            self.bus.publish(events.ASSET_ZOOM_ACTUAL_REQUESTED)
        if imgui.is_item_hovered():
            imgui.set_tooltip("Zoom to 100%")

        imgui.push_text_wrap_pos(0.0)
        imgui.text_disabled("Scroll: zoom  |  Middle mouse or Space + drag: pan")
        imgui.pop_text_wrap_pos()

    def _draw_type_switch(self, doc: ImageDocument) -> None:
        """Pilihan tipe aset: image standalone atau spritesheet."""
        imgui.separator_text("Type")
        is_sheet = doc.is_spritesheet

        if imgui.radio_button("Standalone image", not is_sheet) and is_sheet:
            if doc.regions:
                self._ask_confirm(
                    "Convert to Standalone Image",
                    f"This asset has {len(doc.regions)} region(s).\n"
                    "They will be kept as a backup and restored if you switch "
                    "back to a spritesheet.",
                    "Convert",
                    partial(self._convert_to_image, doc),
                )
            else:
                self._convert_to_image(doc)

        imgui.same_line()
        if imgui.radio_button("Spritesheet", is_sheet) and not is_sheet:
            if doc.set_asset_type("spritesheet"):
                restored = len(doc.regions)
                self.status = (
                    f"Restored {restored} region(s) from backup."
                    if restored
                    else "Click a grid cell on the canvas to create a region."
                )
                self._notify()

    def _draw_grid(self, doc: ImageDocument) -> None:
        """Grid settings. Changes are merged and published once per frame."""
        grid = doc.grid
        imgui.separator_text("Grid")
        imgui.push_text_wrap_pos(0.0)
        imgui.text_disabled(
            "A selection aid only: it never creates or moves regions. "
            "All values are in pixels."
        )
        imgui.pop_text_wrap_pos()

        updates: dict[str, int | bool] = {}
        if imgui.begin_table("##grid_form", 2):
            imgui.table_setup_column(
                "##label",
                int(imgui.TableColumnFlags_.width_fixed),
                imgui.get_font_size() * LABEL_COLUMN_EM,
            )
            imgui.table_setup_column(
                "##value", int(imgui.TableColumnFlags_.width_stretch)
            )

            for label, name_x, name_y, minimum in GRID_FIELDS:
                imgui.table_next_row()
                imgui.table_next_column()
                imgui.align_text_to_frame_padding()
                imgui.text(label)
                imgui.table_next_column()
                imgui.set_next_item_width(-1)
                changed, values = imgui.input_int2(
                    f"##{name_x}", [getattr(grid, name_x), getattr(grid, name_y)]
                )
                if changed:
                    updates[name_x] = max(minimum, values[0])
                    updates[name_y] = max(minimum, values[1])

            imgui.table_next_row()
            imgui.table_next_column()
            imgui.align_text_to_frame_padding()
            imgui.text("Snap")
            imgui.table_next_column()
            changed, snap = imgui.checkbox("Snap to grid", grid.snap)
            if changed:
                updates["snap"] = snap
            if imgui.is_item_hovered():
                imgui.set_tooltip(
                    "On: resizing a region snaps to grid cells.\nOff: free, per pixel."
                )

            imgui.end_table()

        if updates:
            self.bus.publish(events.ASSET_GRID_CHANGE_REQUESTED, updates)

    def _draw_region_list(self, doc: ImageDocument) -> None:
        """Scrollable region list with select, rename and delete."""
        regions = doc.regions
        imgui.separator_text(f"Regions ({len(regions)})")

        if not regions:
            imgui.push_text_wrap_pos(0.0)
            imgui.text_disabled(
                "No regions yet. Click a grid cell on the canvas to create one."
            )
            imgui.pop_text_wrap_pos()
            return

        if self._rename_index >= len(regions):
            self._rename_index = -1

        # Gulir ke region terpilih bila pilihan berubah (mis. dari kanvas).
        if doc.selected_region != self._last_selected:
            self._scroll_pending = True
            self._last_selected = doc.selected_region

        style = imgui.get_style()
        height = min(
            REGION_LIST_MAX_HEIGHT,
            len(regions) * imgui.get_frame_height_with_spacing()
            + style.window_padding.y * 2,
        )
        rename_width = imgui.calc_text_size("Rename").x + style.frame_padding.x * 2
        delete_width = imgui.calc_text_size("Delete").x + style.frame_padding.x * 2

        visible = imgui.begin_child(
            "##asset_regions", imgui.ImVec2(0, height), int(imgui.ChildFlags_.borders)
        )
        if visible and imgui.begin_table(
            "##region_rows", 3, int(imgui.TableFlags_.row_bg)
        ):
            imgui.table_setup_column(
                "##name", int(imgui.TableColumnFlags_.width_stretch)
            )
            imgui.table_setup_column(
                "##rename", int(imgui.TableColumnFlags_.width_fixed), rename_width
            )
            imgui.table_setup_column(
                "##delete", int(imgui.TableColumnFlags_.width_fixed), delete_width
            )
            for index in range(len(regions)):
                self._draw_region_row(doc, index)
            imgui.end_table()
        imgui.end_child()

    def _draw_region_row(self, doc: ImageDocument, index: int) -> None:
        """One region row: normal mode, or inline rename mode."""
        region = doc.regions[index]
        start_rename = False

        imgui.table_next_row()
        imgui.table_next_column()
        imgui.push_id(index)

        if self._rename_index == index:
            if self._rename_focus:
                imgui.set_keyboard_focus_here()
                self._rename_focus = False
            imgui.set_next_item_width(-1)
            committed, self._rename_text = imgui.input_text(
                "##rename",
                self._rename_text,
                int(
                    imgui.InputTextFlags_.enter_returns_true
                    | imgui.InputTextFlags_.auto_select_all
                ),
            )
            imgui.table_next_column()
            ok_clicked = imgui.small_button("OK")
            imgui.table_next_column()
            cancel_clicked = imgui.small_button("Cancel")

            if committed or ok_clicked:
                self._commit_rename(doc, index)
            elif cancel_clicked or imgui.is_key_pressed(imgui.Key.escape):
                self._rename_index = -1
        else:
            x, y, w, h = region.source_rect
            is_selected = doc.selected_region == index
            # allow_overlap: tombol di kolom lain tetap bisa diklik walau
            # selectable membentang di seluruh baris.
            clicked, _ = imgui.selectable(
                f"{region.texture_id}##sel",
                is_selected,
                int(
                    imgui.SelectableFlags_.span_all_columns
                    | imgui.SelectableFlags_.allow_overlap
                ),
            )
            if is_selected and self._scroll_pending:
                imgui.set_scroll_here_y(0.5)
                self._scroll_pending = False
            if clicked:
                self._select_region(index)
            if imgui.is_item_hovered():
                imgui.set_tooltip(
                    f"x={int(x)}  y={int(y)}  {int(w)} x {int(h)} px\nDouble-click to rename"
                )
                start_rename = imgui.is_mouse_double_clicked(imgui.MouseButton_.left)

            imgui.table_next_column()
            start_rename = imgui.small_button("Rename") or start_rename
            imgui.table_next_column()
            if imgui.small_button("Delete"):
                self._ask_confirm(
                    "Delete Region",
                    f"Delete region '{region.texture_id}'?\n"
                    "Map tiles that use it will be marked as missing.",
                    "Delete",
                    partial(self._delete_region, doc, index),
                )

        imgui.pop_id()

        if start_rename:
            self._rename_index = index
            self._rename_text = region.texture_id
            self._rename_focus = True

    def _draw_status(self) -> None:
        """Last action result, dismissable."""
        if not self.status:
            return
        imgui.separator()
        imgui.text_wrapped(self.status)
        if imgui.small_button("Dismiss"):
            self.status = ""

    def _draw_confirm_popup(self) -> None:
        """Modal konfirmasi tunggal untuk semua aksi berisiko."""
        request = self._confirm
        if request is None:
            return

        if self._open_confirm:
            imgui.open_popup(request.title)
            self._open_confirm = False

        center = imgui.get_main_viewport().get_center()
        imgui.set_next_window_pos(
            center, int(imgui.Cond_.appearing), imgui.ImVec2(0.5, 0.5)
        )
        opened, _ = imgui.begin_popup_modal(
            request.title, None, int(imgui.WindowFlags_.always_auto_resize)
        )
        if not opened:
            self._confirm = None
            return

        imgui.push_text_wrap_pos(imgui.get_font_size() * CONFIRM_WRAP_EM)
        imgui.text_wrapped(request.message)
        imgui.pop_text_wrap_pos()
        imgui.separator()

        button_size = imgui.ImVec2(CONFIRM_BUTTON_WIDTH, 0)
        confirmed = imgui.button(request.confirm_label, button_size)
        imgui.same_line()
        cancel_clicked = imgui.button("Cancel", button_size)
        cancelled = cancel_clicked or imgui.is_key_pressed(imgui.Key.escape)

        if confirmed or cancelled:
            self._confirm = None
            imgui.close_current_popup()
        imgui.end_popup()

        if confirmed:
            request.on_confirm()

    # ------------------------------------------------------------------ #
    # Actions
    # ------------------------------------------------------------------ #
    def _change_asset_id(self, doc: ImageDocument, new_id: str) -> None:
        """Minta perubahan Asset ID; laporkan hasilnya lewat status bar."""
        old_id = doc.asset_id
        try:
            self.ctx.one("@Assets").request_change_id(old_id, new_id)
        except Exception:
            logger.exception("Failed to change asset id %r -> %r", old_id, new_id)
            self.ctx.ui.set_status("Failed to change Asset ID", StatusType.ERROR)
            return

        self._id_text = new_id
        self.ctx.ui.set_status(f"Asset ID changed to '{new_id}'")

    def _convert_to_image(self, doc: ImageDocument) -> None:
        """Ubah spritesheet menjadi image standalone; region disimpan sebagai cadangan."""
        had_regions = bool(doc.regions)
        if not doc.set_asset_type("image"):
            return

        self._select_region(-1)
        self.status = "Converted to a standalone image." + (
            " Regions were kept as a backup." if had_regions else ""
        )
        self._notify()

    def _commit_rename(self, doc: ImageDocument, index: int) -> None:
        """Terapkan nama baru region dari input rename, lalu keluar dari mode rename."""
        new_name = self._rename_text.strip()
        self._rename_index = -1

        if not new_name or new_name == doc.regions[index].texture_id:
            return
        if doc.rename_region(index, new_name):
            self.status = f"Region renamed to '{new_name}'."
            self._notify()
        else:
            self.status = (
                f"Cannot rename to '{new_name}': the name is invalid or already used."
            )

    def _delete_region(self, doc: ImageDocument, index: int) -> None:
        """Hapus region dan jaga agar index region terpilih tetap valid."""
        removed = doc.remove_region(index)
        if removed is None:
            self.status = "Could not delete the region."
            return

        selected = doc.selected_region
        if selected == index:
            self._select_region(-1)
        elif selected > index:
            self._select_region(selected - 1)

        self._rename_index = -1
        self.status = (
            f"Region '{removed.texture_id}' deleted. "
            "Map tiles that used it are marked as missing."
        )
        self._notify()


__all__ = ["AssetProperties"]
