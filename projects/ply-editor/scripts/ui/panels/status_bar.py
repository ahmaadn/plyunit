"""Bottom status bar panel with bake indicator, console toggle, and play status."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final

from imgui_bundle import imgui

from scripts.core import events
from scripts.core.models.map_document import MapDocument
from scripts.core.models.ui import StatusType
from scripts.core.models.workspace import ProjectLoadPhase
from scripts.ui import widgets
from scripts.ui.framework import icons, theme
from scripts.ui.framework.text_utils import set_tooltip
from scripts.ui.panels.base import Panel

if TYPE_CHECKING:
    import plyunit
    from scripts.services.jobs import JobService
    from scripts.services.play import PlayService
    from scripts.services.project import ProjectService
    from scripts.ui.framework.layout import DockLayout

__all__ = ("StatusBar",)

_STATUS_ICONS: Final[dict[StatusType, str | None]] = {
    StatusType.ERROR: icons.ERROR,
    StatusType.INFO: icons.INFO,
    StatusType.WARNING: icons.WARNING,
    StatusType.NONE: None,
}


class StatusBar(Panel):
    """Draws the status message strip at the bottom of the window."""

    def __init__(
        self,
        ctx: ProjectService,
        bus: plyunit.EventBus,
        layout: DockLayout,
        *,
        play_service: PlayService,
        jobs: JobService,
    ) -> None:
        super().__init__(ctx, bus)
        self._layout = layout
        self._play_service: PlayService = play_service
        self._jobs: JobService = jobs

    def draw(self) -> None:
        rect = self._layout.status_bar_rect()
        with self._layout.fixed_window("##status", rect, padding=False) as opened:
            if not opened:
                return
            status = self.ctx.ui
            workspace = self.ctx.workspace
            phase = workspace.load_phase
            pad_x = imgui.get_style().window_padding.x
            line_h = imgui.get_text_line_height()
            pad_y = max(0.0, (rect.height - line_h) * 0.5)
            imgui.set_cursor_pos(imgui.ImVec2(pad_x, pad_y))
            if phase is ProjectLoadPhase.SCANNING or (
                workspace.scanning and phase is ProjectLoadPhase.IDLE
            ):
                label = icons.with_icon(
                    icons.REFRESH,
                    f"Scanning project... {workspace.load_scanned_files} files",
                )
                imgui.text(label)
                imgui.same_line()
                imgui.set_cursor_pos_y(max(0.0, (rect.height - 4.0) * 0.5))
                widgets.loading_progress_bar(-1.0, width=72.0, height=4.0)
            elif phase is ProjectLoadPhase.LOADING_ASSETS:
                label = icons.with_icon(
                    icons.REFRESH,
                    f"Loading assets... {workspace.load_done}/{workspace.load_total}",
                )
                imgui.text(label)
                imgui.same_line()
                imgui.set_cursor_pos_y(max(0.0, (rect.height - 4.0) * 0.5))
                frac = workspace.load_done / max(1, workspace.load_total)
                widgets.loading_progress_bar(frac, width=90.0, height=4.0)
            elif phase is ProjectLoadPhase.FAILED:
                err_text = icons.with_icon(
                    icons.ERROR, workspace.load_error or "Project scan failed."
                )
                widgets.error_text(err_text)
            else:
                icon = _STATUS_ICONS.get(status.status_type)
                text = (
                    icons.with_icon(icon, status.status_msg)
                    if icon
                    else status.status_msg
                )
                if status.status_type == StatusType.ERROR:
                    widgets.error_text(text)
                else:
                    imgui.text(text)

            item_gap = imgui.get_style().item_spacing.x
            pending = self._jobs.pending_count
            is_playing = self._play_service.is_running
            right_label = (
                icons.with_icon(icons.PLAY, "Playing | Console")
                if is_playing
                else "Console"
            )
            btn_w = widgets.button_width(right_label) + 12.0
            active_doc = self.ctx.workspace.active
            is_map = isinstance(active_doc, MapDocument)
            assets_label = "Assets"
            assets_w = (widgets.button_width(assets_label) + 12.0) if is_map else 0.0
            assets_cluster_w = (assets_w + item_gap) if is_map else 0.0

            fps = imgui.get_io().framerate
            fps_label = f"{fps:.0f} FPS"
            fps_w = imgui.calc_text_size(fps_label).x
            fps_cluster_w = fps_w + item_gap

            bake_label = f"{icons.REFRESH} Baking ({pending})..." if pending > 0 else ""
            bake_w = (widgets.button_width(bake_label) + 12.0) if bake_label else 0.0

            right_cluster_w = btn_w + assets_cluster_w
            fps_x = max(pad_x, rect.width - right_cluster_w - fps_cluster_w - pad_x)
            if bake_label:
                imgui.set_cursor_pos(
                    imgui.ImVec2(
                        max(pad_x, fps_x - bake_w - item_gap),
                        pad_y,
                    )
                )
                imgui.text_colored(imgui.ImVec4(0.22, 0.74, 0.97, 1.0), bake_label)

            imgui.set_cursor_pos(imgui.ImVec2(fps_x, pad_y))
            with theme.muted_text():
                imgui.text(fps_label)
            ms = (1000.0 / fps) if fps > 0.0 else 0.0
            set_tooltip(f"Frame rate: {fps:.1f} FPS ({ms:.2f} ms)")

            if is_map:
                imgui.set_cursor_pos(
                    imgui.ImVec2(
                        max(pad_x, rect.width - right_cluster_w - pad_x),
                        pad_y - 1.0,
                    )
                )
                if (
                    isinstance(active_doc, MapDocument)
                    and active_doc.map_assets_visible
                ):
                    accent = imgui.get_style().color_(imgui.Col_.check_mark)
                    with theme.style_color(text=accent):
                        if widgets.button(assets_label, small=True, transparent=True):
                            self.bus.publish(events.MAP_ASSETS_PANEL_TOGGLE)
                elif widgets.button(assets_label, small=True, transparent=True):
                    self.bus.publish(events.MAP_ASSETS_PANEL_TOGGLE)
                set_tooltip("Toggle Map Assets drawer")

            imgui.set_cursor_pos(
                imgui.ImVec2(max(pad_x, rect.width - btn_w - pad_x), pad_y - 1.0)
            )
            if is_playing:
                col = self.ctx.global_.ui.color_float(
                    self.ctx.global_.theme, "status_playing"
                )
                with theme.style_color(text=imgui.ImVec4(*col)):
                    if widgets.button(right_label, small=True, transparent=True):
                        self.bus.publish(events.APP_CONSOLE_TOGGLE)
            else:
                if widgets.button(right_label, small=True, transparent=True):
                    self.bus.publish(events.APP_CONSOLE_TOGGLE)
            set_tooltip("Toggle Console panel")
