"""Modal prompt for choosing ``assets_root`` when opening a new project folder."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from imgui_bundle import imgui

from scripts.core.models.project import normalize_assets_root
from scripts.ui import widgets
from scripts.ui.framework import icons, imgui_ctx, theme
from scripts.utils.dialog import ask_project_folder

__all__ = ("AssetsRootModal",)

_MODAL_TITLE = "Setup New Project"


class AssetsRootModal:
    """Prompts for the initial ``assets_root`` when ``.ply-editor/`` is missing."""

    def __init__(self, widget_id: str = "assets_root_setup_modal") -> None:
        self.id = widget_id
        self._project_root: Path | None = None
        self._on_confirm: Callable[[Path, str], None] | None = None
        self._assets_root_buf: str = "/data"
        self._error: str = ""
        self._should_open: bool = False
        self._focus_input: bool = False

    def open(
        self,
        project_root: Path,
        on_confirm: Callable[[Path, str], None],
        *,
        default_assets_root: str = "/data",
    ) -> None:
        """Schedule the setup modal for ``project_root`` on the next frame."""
        self._project_root = project_root.resolve()
        self._on_confirm = on_confirm
        self._assets_root_buf = default_assets_root
        self._error = ""
        self._should_open = True
        self._focus_input = True

    def reset(self) -> None:
        """Clear any pending or visible modal state."""
        self._project_root = None
        self._on_confirm = None
        self._error = ""
        self._should_open = False
        self._focus_input = False

    def _resolved_preview(self, project_root: Path, normalized: str) -> Path:
        rel = normalized.strip("/")
        return (project_root / rel).resolve() if rel else project_root

    def draw(self) -> None:
        """Draw the modal when active and invoke ``on_confirm`` on submit."""
        project_root = self._project_root
        on_confirm = self._on_confirm
        if project_root is None or on_confirm is None:
            return

        confirmed_value: str | None = None
        with theme.id_scope(self.id):
            if self._should_open:
                imgui.open_popup(_MODAL_TITLE)
                self._should_open = False

            center = imgui.get_main_viewport().get_center()
            imgui.set_next_window_pos(
                center, int(imgui.Cond_.appearing), imgui.ImVec2(0.5, 0.5)
            )
            flags = int(imgui.WindowFlags_.always_auto_resize)
            with imgui_ctx.popup_modal(_MODAL_TITLE, None, flags) as (opened, _visible):
                if not opened:
                    self.reset()
                    return

                with theme.text_wrap(imgui.get_font_size() * 28.0):
                    imgui.text_wrapped(
                        "No .ply-editor folder was found in this project. "
                        "Choose where your assets live (relative to the project root)."
                    )
                    widgets.disabled_text(str(project_root), wrapped=True)

                widgets.vspace(6.0)
                imgui.text_unformatted("Assets folder")

                browse_w = widgets.icon_button_width(icons.FOLDER_OPEN)
                spacing = imgui.get_style().item_spacing.x
                input_w = max(240.0, imgui.get_font_size() * 18.0 - browse_w - spacing)
                if self._focus_input:
                    imgui.set_keyboard_focus_here()
                    self._focus_input = False
                imgui.set_next_item_width(input_w)
                enter_pressed, self._assets_root_buf = imgui.input_text_with_hint(
                    "##assets_root_input",
                    "/data",
                    self._assets_root_buf,
                    int(imgui.InputTextFlags_.enter_returns_true),
                )

                imgui.same_line()
                if widgets.icon_button(
                    icons.FOLDER_OPEN,
                    id_suffix="setup_assets_browse",
                    tooltip="Choose assets folder inside project",
                ):
                    chosen = ask_project_folder(
                        title="Select Assets Folder",
                        initial_dir=project_root,
                    )
                    if chosen:
                        chosen_path = Path(chosen).resolve()
                        if chosen_path.is_relative_to(project_root):
                            rel = chosen_path.relative_to(project_root).as_posix()
                            self._assets_root_buf = "/" if rel == "." else f"/{rel}"
                            self._error = ""
                        else:
                            self._error = (
                                "Assets folder must be inside the project root."
                            )

                preview_norm = normalize_assets_root(
                    self._assets_root_buf, project_root
                )
                if preview_norm is not None:
                    resolved = self._resolved_preview(project_root, preview_norm)
                    widgets.disabled_text(str(resolved), wrapped=True)
                    if not resolved.is_dir():
                        widgets.disabled_text(
                            "(Folder does not exist yet)", wrapped=True
                        )
                elif not self._error:
                    self._error = "Assets folder must be inside the project root."

                if self._error:
                    widgets.vspace(4.0)
                    widgets.error_text(self._error, wrapped=True)

                widgets.vspace(8.0)
                imgui.separator()
                widgets.vspace(4.0)

                btn_size = imgui.ImVec2(120.0, 0.0)
                confirm_clicked = (
                    imgui.button("Open Project", btn_size) or enter_pressed
                )
                imgui.same_line()
                cancel_clicked = imgui.button("Cancel", btn_size) or (
                    imgui.is_key_pressed(imgui.Key.escape)
                )

                if confirm_clicked:
                    normalized = normalize_assets_root(
                        self._assets_root_buf, project_root
                    )
                    if normalized is None:
                        self._error = "Assets folder must be inside the project root."
                    else:
                        confirmed_value = normalized
                        self.reset()
                        imgui.close_current_popup()
                elif cancel_clicked:
                    self.reset()
                    imgui.close_current_popup()

        if confirmed_value is not None:
            on_confirm(project_root, confirmed_value)
