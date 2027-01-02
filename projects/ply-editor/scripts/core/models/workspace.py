"""Pure session state: open tabs, active tab, and scan status."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from scripts.core.models.document import Document, DocumentKind

__all__ = ("Document", "ProjectLoadPhase", "WorkspaceState")


class ProjectLoadPhase(StrEnum):
    """Phases of opening or rescanning a project."""

    IDLE = "idle"
    SCANNING = "scanning"
    LOADING_ASSETS = "loading_assets"
    FAILED = "failed"


@dataclass
class WorkspaceState:
    """Active editor session state (open tabs, active tab, loading state)."""

    scanning: bool = False
    load_phase: ProjectLoadPhase = ProjectLoadPhase.IDLE
    load_scanned_files: int = 0
    load_done: int = 0
    load_total: int = 0
    load_error: str | None = None
    tabs: list[Document] = field(default_factory=list)
    active_index: int = -1

    def __post_init__(self) -> None:
        self._force_select_tab: int | None = None

    @property
    def is_loading(self) -> bool:
        return self.load_phase in (
            ProjectLoadPhase.SCANNING,
            ProjectLoadPhase.LOADING_ASSETS,
        )

    def begin_scan(self) -> None:
        self.scanning = True
        self.load_phase = ProjectLoadPhase.SCANNING
        self.load_scanned_files = 0
        self.load_done = 0
        self.load_total = 0
        self.load_error = None

    def begin_asset_load(self, total: int) -> None:
        self.scanning = False
        self.load_phase = ProjectLoadPhase.LOADING_ASSETS
        self.load_done = 0
        self.load_total = max(0, total)
        self.load_error = None

    def finish_load(self) -> None:
        self.scanning = False
        self.load_phase = ProjectLoadPhase.IDLE
        self.load_error = None

    def fail_load(self, message: str) -> None:
        self.scanning = False
        self.load_phase = ProjectLoadPhase.FAILED
        self.load_error = message

    @property
    def active(self) -> Document | None:
        if 0 <= self.active_index < len(self.tabs):
            return self.tabs[self.active_index]
        return None

    @property
    def is_empty(self) -> bool:
        return not self.tabs

    @property
    def dirty_tabs(self) -> list[Document]:
        return [tab for tab in self.tabs if tab.dirty]

    def index_of_path(self, path: Path) -> int:
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        for i, tab in enumerate(self.tabs):
            if tab.path is None:
                continue
            try:
                tab_resolved = tab.path.resolve()
            except OSError:
                tab_resolved = tab.path
            if tab_resolved == resolved:
                return i
        return -1

    def unique_suffixes(self) -> dict[int, str]:
        counts: dict[str, int] = {}
        for tab in self.tabs:
            counts[tab.title] = counts.get(tab.title, 0) + 1

        out: dict[int, str] = {}
        for i, tab in enumerate(self.tabs):
            if counts.get(tab.title, 0) <= 1 or tab.path is None:
                out[i] = ""
                continue
            out[i] = tab.path.parent.name or ""
        return out

    def add(self, document: Document, *, activate: bool = True) -> Document:
        self.tabs.append(document)
        if activate or self.active_index < 0:
            self.active_index = len(self.tabs) - 1
        return document

    def activate(self, index: int) -> bool:
        if not (0 <= index < len(self.tabs)):
            return False
        self.active_index = index
        return True

    def activate_path(self, path: Path) -> bool:
        index = self.index_of_path(path)
        if index < 0:
            return False
        self.active_index = index
        return True

    def close(self, index: int) -> Document | None:
        if not (0 <= index < len(self.tabs)):
            return None
        tab = self.tabs.pop(index)

        if not self.tabs:
            self.active_index = -1
        elif index < self.active_index:
            self.active_index -= 1
        elif index == self.active_index:
            self.active_index = min(index, len(self.tabs) - 1)
        return tab

    def close_others(self, keep_index: int) -> list[Document]:
        if not (0 <= keep_index < len(self.tabs)):
            return []
        keep = self.tabs[keep_index]
        closed = [tab for i, tab in enumerate(self.tabs) if i != keep_index]
        self.tabs = [keep]
        self.active_index = 0
        return closed

    def close_all(self) -> list[Document]:
        closed = list(self.tabs)
        self.tabs.clear()
        self.active_index = -1
        return closed

    def move(self, from_index: int, to_index: int) -> bool:
        if not (0 <= from_index < len(self.tabs)):
            return False
        if not (0 <= to_index < len(self.tabs)) or from_index == to_index:
            return False

        tab = self.tabs.pop(from_index)
        self.tabs.insert(to_index, tab)

        active = self.active_index
        if active == from_index:
            self.active_index = to_index
        elif from_index < active <= to_index:
            self.active_index -= 1
        elif to_index <= active < from_index:
            self.active_index += 1
        return True

    def next_tab(self) -> bool:
        if len(self.tabs) < 2:
            return False
        self.active_index = (self.active_index + 1) % len(self.tabs)
        return True

    def previous_tab(self) -> bool:
        if len(self.tabs) < 2:
            return False
        self.active_index = (self.active_index - 1) % len(self.tabs)
        return True

    def index_of_kind(self, kind: DocumentKind) -> list[int]:
        return [i for i, tab in enumerate(self.tabs) if tab.kind is kind]

    def open_paths(self, kind: DocumentKind | None = None) -> list[str]:
        return [
            str(tab.path)
            for tab in self.tabs
            if tab.path is not None and (kind is None or tab.kind is kind)
        ]

    def select_tab_externally(self, index: int) -> None:
        self._force_select_tab = index

    def consume_forced_tab(self) -> int | None:
        idx = self._force_select_tab
        self._force_select_tab = None
        return idx
