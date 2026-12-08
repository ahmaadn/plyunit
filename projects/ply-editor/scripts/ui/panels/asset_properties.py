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
from functools import partial
from typing import TYPE_CHECKING, Final

from imgui_bundle import imgui

from scripts.app import events
from scripts.state.ui import StatusType
from scripts.ui import theme, widgets
from scripts.ui.panel import Panel
from scripts.ui.text_utils import set_tooltip

if TYPE_CHECKING:
    from scripts.state.documents.asset_document import ImageDocument

__all__ = ("AssetProperties",)


logger = logging.getLogger(__name__)

LABEL_COLUMN_EM: Final[float] = 6.0
REGION_LIST_MAX_HEIGHT: Final[float] = 240.0
CONFIRM_BUTTON_WIDTH: Final[float] = 110.0
CONFIRM_WRAP_EM: Final[float] = 24.0

# (label, field X, field Y, nilai minimum)
GRID_FIELDS: Final[tuple[tuple[str, str, str, int], ...]] = (
    ("Cell size", "cell_width", "cell_height", 1),
    ("Offset", "offset_x", "offset_y", 0),
    ("Spacing", "spacing_x", "spacing_y", 0),
    ("Margin", "margin_x", "margin_y", 0),
)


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
        self._rename = widgets.InlineRename("region_rename")
        self._confirm = widgets.ConfirmModal(
            "asset_confirm",
            button_width=CONFIRM_BUTTON_WIDTH,
            wrap_em=CONFIRM_WRAP_EM,
        )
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

        self._rename.cancel()
        self._confirm.reset()

        self._last_selected: int = -2
        self._scroll_pending: bool = False

    def _notify(self) -> None:
        self.bus.publish(events.ASSET_CHANGED)

    def _select_region(self, index: int) -> None:
        """Ubah region terpilih lalu beri tahu pemilik panel (mis. kanvas)."""
        self.bus.publish(events.REGION_SELECTED, index)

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

        if widgets.status_banner(self.status):
            self.status = ""
        self._confirm.draw()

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

        with widgets.form_table("##asset_form", label_em=LABEL_COLUMN_EM) as opened:
            if opened:
                # Asset ID. Teks disimpan di panel agar tidak hilang saat tombol
                # Apply diklik (input kehilangan fokus sebelum klik terdaftar).
                with widgets.form_row("Asset ID", stretch_width=False):
                    apply_width = widgets.button_width("Apply")
                    imgui.set_next_item_width(-(apply_width + style.item_spacing.x))
                    _, self._id_text = imgui.input_text("##asset_id", self._id_text)
                    imgui.same_line()
                    with theme.disabled(not can_apply):
                        apply_clicked = imgui.button("Apply")

                if id_error:
                    widgets.form_error_row(id_error)

                # Display name. Diterapkan saat Enter atau saat fokus berpindah.
                with widgets.form_row("Name"):
                    if not self._name_editing:
                        self._name_text = doc.title
                    _, self._name_text = imgui.input_text(
                        "##display_name", self._name_text
                    )
                    self._name_editing = imgui.is_item_active()
                    if imgui.is_item_deactivated_after_edit() and doc.set_display_name(
                        self._name_text.strip()
                    ):
                        self._notify()

        if apply_clicked:
            self._confirm.open(
                "Change Asset ID",
                f"Change the Asset ID from '{doc.asset_id}' to '{new_id}'?\n"
                "Anything that references the old ID may be affected.",
                "Change",
                partial(self._change_asset_id, doc, new_id),
            )

        if widgets.button("Fit", tooltip="Fit the whole image in the viewport"):
            self.bus.publish(events.ASSET_FIT_REQUESTED)
        imgui.same_line()
        if widgets.button("1:1", tooltip="Zoom to 100%"):
            self.bus.publish(events.ASSET_ZOOM_ACTUAL_REQUESTED)

        widgets.disabled_text(
            "Scroll: zoom  |  Middle mouse or Space + drag: pan", wrapped=True
        )

    def _draw_type_switch(self, doc: ImageDocument) -> None:
        """Pilihan tipe aset: image standalone atau spritesheet."""
        imgui.separator_text("Type")
        is_sheet = doc.is_spritesheet

        if imgui.radio_button("Standalone image", not is_sheet) and is_sheet:
            if doc.regions:
                self._confirm.open(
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
        if (
            imgui.radio_button("Spritesheet", is_sheet)
            and not is_sheet
            and doc.set_asset_type("spritesheet")
        ):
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
        widgets.disabled_text(
            "A selection aid only: it never creates or moves regions. "
            "All values are in pixels.",
            wrapped=True,
        )

        updates: dict[str, int | bool] = {}
        with widgets.form_table("##grid_form", label_em=LABEL_COLUMN_EM) as opened:
            if opened:
                for label, name_x, name_y, minimum in GRID_FIELDS:
                    with widgets.form_row(label):
                        changed, values = imgui.input_int2(
                            f"##{name_x}",
                            [getattr(grid, name_x), getattr(grid, name_y)],
                        )
                        if changed:
                            updates[name_x] = max(minimum, values[0])
                            updates[name_y] = max(minimum, values[1])

                with widgets.form_row("Snap", stretch_width=False):
                    changed, snap = imgui.checkbox("Snap to grid", grid.snap)
                    if changed:
                        updates["snap"] = snap
                    set_tooltip(
                        "On: resizing a region snaps to grid cells.\n"
                        "Off: free, per pixel."
                    )

        if updates:
            self.bus.publish(events.ASSET_GRID_CHANGE_REQUESTED, updates)

    def _draw_region_list(self, doc: ImageDocument) -> None:
        """Scrollable region list with select, rename and delete."""
        regions = doc.regions
        imgui.separator_text(f"Regions ({len(regions)})")

        if not regions:
            widgets.disabled_text(
                "No regions yet. Click a grid cell on the canvas to create one.",
                wrapped=True,
            )
            return

        if isinstance(self._rename.active_key, int) and self._rename.active_key >= len(
            regions
        ):
            self._rename.cancel()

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
        rename_width = widgets.button_width("Rename")
        delete_width = widgets.button_width("Delete")

        with widgets.bordered_child("##asset_regions", height=height) as visible:
            if not visible:
                return
            with widgets.table(
                "##region_rows",
                [
                    ("##name", None),
                    ("##rename", rename_width),
                    ("##delete", delete_width),
                ],
                flags=int(imgui.TableFlags_.row_bg),
            ) as table_open:
                if table_open:
                    for index in range(len(regions)):
                        self._draw_region_row(doc, index)

    def _draw_region_row(self, doc: ImageDocument, index: int) -> None:
        """One region row: normal mode, or inline rename mode."""
        region = doc.regions[index]
        start_rename = False

        imgui.table_next_row()
        imgui.table_next_column()
        with theme.id_scope(index):
            if self._rename.is_editing(index):
                enter_committed = self._rename.draw_input()
                imgui.table_next_column()
                ok_clicked = imgui.small_button("OK")
                imgui.table_next_column()
                cancel_clicked = imgui.small_button("Cancel")

                committed, new_name = self._rename.resolve(
                    committed=enter_committed or ok_clicked,
                    cancelled=cancel_clicked,
                )
                if committed:
                    self._apply_rename(doc, index, new_name)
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
                    dims = f"x={int(x)}  y={int(y)}  {int(w)} x {int(h)} px"
                    imgui.set_tooltip(f"{dims}\nDouble-click to rename")
                    start_rename = imgui.is_mouse_double_clicked(
                        imgui.MouseButton_.left
                    )

                imgui.table_next_column()
                start_rename = imgui.small_button("Rename") or start_rename
                imgui.table_next_column()
                if imgui.small_button("Delete"):
                    self._confirm.open(
                        "Delete Region",
                        f"Delete region '{region.texture_id}'?\n"
                        "Map tiles that use it will be marked as missing.",
                        "Delete",
                        partial(self._delete_region, doc, index),
                    )

        if start_rename:
            self._rename.start(index, region.texture_id)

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
        """Ubah spritesheet menjadi image standalone; region disimpan cadangan."""
        had_regions = bool(doc.regions)
        if not doc.set_asset_type("image"):
            return

        self._select_region(-1)
        self.status = "Converted to a standalone image." + (
            " Regions were kept as a backup." if had_regions else ""
        )
        self._notify()

    def _apply_rename(self, doc: ImageDocument, index: int, new_name: str) -> None:
        """Terapkan nama baru region dari komponen inline rename."""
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

        self._rename.cancel()
        self.status = (
            f"Region '{removed.texture_id}' deleted. "
            "Map tiles that used it are marked as missing."
        )
        self._notify()
