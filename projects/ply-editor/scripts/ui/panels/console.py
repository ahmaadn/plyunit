"""Editor log console panel registered via ``@register_panel('console')``."""

from __future__ import annotations

import logging
import time
from typing import TYPE_CHECKING, ClassVar

from imgui_bundle import imgui

from scripts.ui import widgets
from scripts.ui.framework import icons, imgui_ctx
from scripts.ui.framework.registry import register_panel
from scripts.ui.panels.base import DockPanel

if TYPE_CHECKING:
    from scripts.core.engine_port import ServiceLocator
    from scripts.services.log_service import LogService

__all__ = ("ConsolePanel",)

_LEVEL_OPTIONS: tuple[tuple[int, str], ...] = (
    (logging.DEBUG, "DEBUG"),
    (logging.INFO, "INFO"),
    (logging.WARNING, "WARNING"),
    (logging.ERROR, "ERROR"),
)


@register_panel("console")
class ConsolePanel(DockPanel):
    """Scrollable log viewer backed by :class:`LogService`."""

    title: ClassVar[str] = "Console"

    def __init__(self, services: ServiceLocator) -> None:
        super().__init__(services)
        self._log_service: LogService | None = None
        self._min_level: int = logging.DEBUG
        self._query: str = ""
        self._auto_scroll: bool = True
        self._last_version: int = -1

    def bind(self, *, log_service: LogService) -> None:
        self._log_service = log_service

    def draw_content(self) -> None:
        if self._log_service is None:
            widgets.disabled_text("Log service is not bound.", wrapped=True)
            return

        if widgets.button("Clear", tooltip="Clear console buffer"):
            self._log_service.clear()
        imgui.same_line()

        current_label = next(
            (name for lvl, name in _LEVEL_OPTIONS if lvl == self._min_level), "DEBUG"
        )
        imgui.set_next_item_width(100.0)
        if imgui.begin_combo("##console_level", current_label):
            try:
                for lvl, name in _LEVEL_OPTIONS:
                    clicked, _ = imgui.selectable(name, lvl == self._min_level)
                    if clicked:
                        self._min_level = lvl
            finally:
                imgui.end_combo()
        imgui.same_line()

        changed, self._auto_scroll = imgui.checkbox("Auto-scroll", self._auto_scroll)
        _ = changed
        imgui.same_line()

        changed, text = widgets.search_input(
            "##console_search",
            self._query,
            hint="Filter logs...",
            width=max(80.0, imgui.get_content_region_avail().x),
        )
        if changed:
            self._query = text

        imgui.separator()

        entries = self._log_service.entries(
            min_level=self._min_level, query=self._query
        )
        with imgui_ctx.child(
            "##console_scroll",
            imgui.ImVec2(0.0, 0.0),
            int(imgui.ChildFlags_.borders),
            int(imgui.WindowFlags_.horizontal_scrollbar),
        ) as visible:
            if not visible:
                return
            if not entries:
                widgets.disabled_text("No log entries.")
                return
            for idx, entry in enumerate(entries):
                imgui.push_id(idx)
                try:
                    ts = time.strftime("%H:%M:%S", time.localtime(entry.timestamp))
                    line = (
                        f"[{ts}] [{entry.level}] {entry.logger_name}: {entry.message}"
                    )
                    if entry.levelno >= logging.ERROR:
                        imgui.push_style_color(
                            imgui.Col_.text, imgui.ImVec4(1.0, 0.4, 0.4, 1.0)
                        )
                        try:
                            imgui.text_unformatted(f"{icons.ERROR} {line}")
                        finally:
                            imgui.pop_style_color()
                    elif entry.levelno >= logging.WARNING:
                        imgui.push_style_color(
                            imgui.Col_.text, imgui.ImVec4(1.0, 0.82, 0.35, 1.0)
                        )
                        try:
                            imgui.text_unformatted(f"{icons.WARNING} {line}")
                        finally:
                            imgui.pop_style_color()
                    else:
                        imgui.text_unformatted(line)
                finally:
                    imgui.pop_id()

            if self._auto_scroll and self._log_service.version != self._last_version:
                imgui.set_scroll_here_y(1.0)
                self._last_version = self._log_service.version
