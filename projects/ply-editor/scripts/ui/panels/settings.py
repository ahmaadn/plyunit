"""Project settings panel for the left sidebar."""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from imgui_bundle import imgui

from scripts.core import limits
from scripts.core.models.map_document import MapDocument
from scripts.core.models.project import normalize_assets_root
from scripts.core.models.ui import StatusType
from scripts.ui import widgets
from scripts.ui.framework import icons, text_utils
from scripts.ui.panels.base import DockPanel
from scripts.ui.panels.map_inspector import (
    draw_auto_clear_empty_chunks_toggle,
    draw_clear_empty_chunks_button,
)
from scripts.utils.dialog import ask_project_folder

if TYPE_CHECKING:
    from scripts.services.history import HistoryService
    from scripts.services.project import ProjectService

__all__ = ("SettingsPanel",)


class SettingsPanel(DockPanel):
    """Project-level settings (identity, assets folder, empty-chunk helpers)."""

    title: ClassVar[str] = "Settings"

    def __init__(
        self,
        *,
        project: ProjectService,
        history: HistoryService,
    ) -> None:
        super().__init__()
        self._project: ProjectService = project
        self._history: HistoryService = history
        self._assets_root_buf: str = ""
        self._assets_root_synced: tuple[Path, str] | None = None

    def apply_assets_root(self, raw: str) -> None:
        """Validate, store, and persist the project's relative assets folder."""
        normalized = normalize_assets_root(raw, self._project.project_root)
        if normalized is None:
            self._assets_root_buf = self._project.project.assets_root
            self._project.ui.set_status(
                "Assets folder must be inside the project root.",
                status=StatusType.WARNING,
            )
            return

        self._project.project.assets_root = normalized
        self._assets_root_buf = normalized
        self._assets_root_synced = (self._project.project_root, normalized)
        if self._project.project_active:
            self._project.save_project_config()
            self._project.ui.set_status(
                f"Assets folder set to {normalized}", status=StatusType.INFO
            )

    def _draw_assets_root_setting(self) -> None:
        current = self._project.project.assets_root
        sync_key = (self._project.project_root, current)
        if self._assets_root_synced != sync_key:
            self._assets_root_synced = sync_key
            self._assets_root_buf = current

        imgui.text_unformatted("Assets folder")
        text_utils.set_tooltip(
            "Relative folder under the project root used as the base for saved "
            "image_path entries. Default: /data"
        )
        browse_w = widgets.icon_button_width(icons.FOLDER_OPEN)
        spacing = imgui.get_style().item_spacing.x
        input_w = max(1.0, imgui.get_content_region_avail().x - browse_w - spacing)
        imgui.set_next_item_width(input_w)
        flags = int(imgui.InputTextFlags_.enter_returns_true)
        submitted, self._assets_root_buf = imgui.input_text_with_hint(
            "##settings_assets_root", "/data", self._assets_root_buf, flags
        )
        if (
            submitted or imgui.is_item_deactivated_after_edit()
        ) and self._assets_root_buf.strip() != current:
            self.apply_assets_root(self._assets_root_buf)

        imgui.same_line()
        if widgets.icon_button(
            icons.FOLDER_OPEN,
            id_suffix="settings_assets_browse",
            tooltip="Choose assets folder inside project",
        ):
            chosen = ask_project_folder(
                title="Select Assets Folder",
                initial_dir=self._project.project_root,
            )
            if chosen:
                chosen_path = Path(chosen).resolve()
                proj_root = self._project.project_root.resolve()
                if chosen_path.is_relative_to(proj_root):
                    rel = chosen_path.relative_to(proj_root).as_posix()
                    self.apply_assets_root("/" if rel == "." else rel)
                else:
                    self._project.ui.set_status(
                        "Assets folder must be inside the project root.",
                        status=StatusType.WARNING,
                    )

        resolved = self._project.project.resolve_assets_dir(self._project.project_root)
        widgets.disabled_text(str(resolved), wrapped=True)
        if not resolved.is_dir():
            widgets.disabled_text("(Folder does not exist yet)", wrapped=True)

    def draw_content(self) -> None:
        widgets.vspace(6.0)
        proj_name = self._project.project.name or "(No Project)"
        imgui.text_unformatted(f"Project: {proj_name}")
        widgets.disabled_text(f"{limits.APP_NAME} v{limits.APP_VERSION}")
        imgui.separator()
        widgets.vspace(4.0)

        self._draw_assets_root_setting()
        imgui.separator()
        widgets.vspace(4.0)

        draw_auto_clear_empty_chunks_toggle(
            self._project,
            id_suffix="settings_auto_clear_empty_chunks",
        )

        widgets.vspace(6.0)
        doc = self._project.workspace.active
        if isinstance(doc, MapDocument):
            empty_count = doc.empty_chunk_count()
            widgets.disabled_text(f"Empty chunks in active map: {empty_count}")
            draw_clear_empty_chunks_button(
                doc,
                project=self._project,
                history=self._history,
                id_suffix="settings_clear_empty_chunks",
            )
        else:
            widgets.disabled_text("Open a map to clear empty chunks.", wrapped=True)
