"""File tree builder service powering the Explorer panel."""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TYPE_CHECKING

from scripts.core.models.file_tree_types import DirEntry, FileEntry, FileKind
from scripts.core.models.scan_types import ScanEntry

if TYPE_CHECKING:
    from scripts.core.models.scan_types import ScanResult

__all__ = ("DirEntry", "FileEntry", "FileKind", "FileTree")

logger = logging.getLogger(__name__)


class FileTree:
    """Tree of project contents built from a ``ScanResult``."""

    def __init__(self, root_path: Path = Path()) -> None:
        self.root_path = root_path
        self.root = DirEntry(name=root_path.name, relative="")
        self._by_relative: dict[str, FileEntry] = {}

    def reset(self) -> None:
        self.root_path = Path()
        self.root = DirEntry(name="", relative="")
        self._by_relative.clear()

    def build(
        self,
        root_path: Path,
        result: ScanResult,
        *,
        resolve_asset_id: Callable[[ScanEntry], str | None] | None = None,
    ) -> int:
        self.root_path = root_path
        self.root = DirEntry(name=self.root_path.name, relative="")
        self._by_relative.clear()

        for relative in result.directories:
            self._ensure_dir(relative)

        for entry in result.images:
            self._add_file(entry, FileKind.IMAGE, resolve_asset_id)
        for entry in result.image_configs:
            self._add_file(entry, FileKind.SIDECAR, resolve_asset_id)
        for entry in result.animations:
            self._add_file(entry, FileKind.ANIMATION, resolve_asset_id)
        for entry in result.fonts:
            self._add_file(entry, FileKind.FONT, resolve_asset_id)
        for entry in result.audio:
            self._add_file(entry, FileKind.AUDIO, resolve_asset_id)
        for entry in result.maps:
            self._add_file(entry, FileKind.MAP, resolve_asset_id)
        for entry in result.other:
            self._add_file(entry, FileKind.OTHER, resolve_asset_id)

        self._sort(self.root)
        logger.info("File tree: %d files in %s", len(self._by_relative), self.root_path)
        return len(self._by_relative)

    def _ensure_dir(self, relative: str) -> DirEntry:
        node = self.root
        for part in relative.split("/"):
            if not part:
                continue
            child = node.children.get(part)
            if child is None:
                child_rel = f"{node.relative}/{part}" if node.relative else part
                child = DirEntry(name=part, relative=child_rel)
                node.children[part] = child
            node = child
        return node

    def _add_file(
        self,
        entry: ScanEntry,
        kind: FileKind,
        resolve_asset_id: Callable[[ScanEntry], str | None] | None,
    ) -> None:
        parent_rel, _, name = entry.relative.rpartition("/")
        node = self._ensure_dir(parent_rel) if parent_rel else self.root

        asset_id = None
        if resolve_asset_id is not None and kind in (FileKind.IMAGE, FileKind.SIDECAR):
            asset_id = resolve_asset_id(entry)

        file_entry = FileEntry(
            name=name or entry.relative,
            path=entry.path,
            relative=entry.relative,
            kind=kind,
            asset_id=asset_id,
            suffix=entry.suffix,
        )
        node.files.append(file_entry)
        self._by_relative[entry.relative] = file_entry

    def _sort(self, node: DirEntry) -> None:
        node.children = dict(
            sorted(node.children.items(), key=lambda kv: kv[0].lower())
        )
        node.files.sort(key=lambda f: f.name.lower())
        for child in node.children.values():
            self._sort(child)

    def bind_asset_ids(
        self, resolve_asset_id: Callable[[ScanEntry], str | None]
    ) -> None:
        """Attach resolved asset IDs onto existing image/sidecar entries in place."""
        for entry in self._by_relative.values():
            if entry.kind not in (FileKind.IMAGE, FileKind.SIDECAR):
                continue
            scan_entry = ScanEntry(
                path=entry.path,
                relative=entry.relative,
                suffix=entry.suffix,
            )
            entry.asset_id = resolve_asset_id(scan_entry)

    def open_dir_paths(self) -> set[str]:
        """Return relative paths of currently expanded directories."""
        opened: set[str] = set()

        def _walk(node: DirEntry) -> None:
            if node.relative and node.is_open:
                opened.add(node.relative)
            for child in node.children.values():
                _walk(child)

        _walk(self.root)
        return opened

    def restore_open_dirs(self, paths: set[str]) -> None:
        """Restore expanded state for directories present in ``paths``."""
        if not paths:
            return

        def _walk(node: DirEntry) -> None:
            if node.relative in paths:
                node.is_open = True
            for child in node.children.values():
                _walk(child)

        _walk(self.root)

    def get(self, relative: str) -> FileEntry | None:
        return self._by_relative.get(relative)

    def directory(self, relative: str) -> DirEntry | None:
        if not relative:
            return self.root
        node = self.root
        for part in relative.split("/"):
            child = node.children.get(part)
            if child is None:
                return None
            node = child
        return node

    def absolute(self, relative: str) -> Path:
        return self.root_path / relative if relative else self.root_path

    @property
    def file_count(self) -> int:
        return len(self._by_relative)

    @property
    def is_empty(self) -> bool:
        return not self._by_relative and not self.root.children

    def search(self, query: str, *, relevant_only: bool = False) -> Sequence[FileEntry]:
        needle = query.strip().lower()
        out = [
            f
            for f in self.root.iter_files()
            if (not relevant_only or f.kind.is_relevant)
            and (not needle or needle in f.relative.lower())
        ]
        out.sort(key=lambda f: f.relative.lower())
        return out
