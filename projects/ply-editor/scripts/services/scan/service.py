"""Project file scanning and background scan coordination service."""

from __future__ import annotations

import logging
import os
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from enum import IntEnum, auto
from pathlib import Path
from typing import TYPE_CHECKING

import plyunit
from scripts.core import limits
from scripts.core.models.scan_types import (
    JSON_KIND_ANIMATION,
    JSON_KIND_IMAGE_CONFIG,
    JSON_KIND_MAP,
    JSON_KIND_OTHER,
    JSONKind,
    ScanEntry,
    ScanResult,
)
from scripts.core.models.ui import StatusType
from scripts.core.models.workspace import ProjectLoadPhase

if TYPE_CHECKING:
    from scripts.core.exclude import ExcludeRules
    from scripts.services.project import ProjectService

__all__ = (
    "JSON_KIND_ANIMATION",
    "JSON_KIND_IMAGE_CONFIG",
    "JSON_KIND_MAP",
    "JSON_KIND_OTHER",
    "JSONKind",
    "ScanEntry",
    "ScanJob",
    "ScanProgress",
    "ScanResult",
    "ScanState",
    "ScanWorker",
    "classify_json",
    "iter_files",
    "scan_project",
)

logger = logging.getLogger(__name__)


def classify_json(path: Path, *, probe_bytes: int = limits.MAP_PROBE_BYTES) -> JSONKind:
    """Guess what kind of editor JSON a file is by probing its header."""
    try:
        with open(path, encoding="utf-8", errors="ignore") as f:
            head = f.read(probe_bytes)
    except OSError:
        return JSON_KIND_OTHER

    if (
        ('"tile_size"' in head and '"chunk_size"' in head)
        or '"map_type"' in head
        or ('"tilesets"' in head and '"chunks"' in head)
    ):
        return JSON_KIND_MAP
    if '"group"' in head or '"animations"' in head:
        return JSON_KIND_ANIMATION
    if '"image_path"' in head or '"texture"' in head:
        return JSON_KIND_IMAGE_CONFIG
    return JSON_KIND_OTHER


def iter_files(
    root: Path,
    rules: ExcludeRules,
    *,
    should_cancel: Callable[[], bool] | None = None,
    on_directory: Callable[[str], None] | None = None,
    on_pruned: Callable[[str], None] | None = None,
    follow_symlinks: bool = False,
) -> Iterator[ScanEntry]:
    """Walk ``root`` iteratively, pruning excluded folders before entry."""
    try:
        base = root.resolve()
    except OSError:
        logger.warning("Scan root is unreadable: %s", root)
        return

    if not base.is_dir():
        logger.warning("Scan root is not a folder: %s", base)
        return

    stack: list[tuple[Path, str]] = [(base, "")]
    try:
        root_real = os.path.realpath(base)
    except OSError:
        root_real = str(base)
    seen_dirs: set[str] = {root_real}

    while stack:
        if should_cancel is not None and should_cancel():
            return

        current, relative = stack.pop()
        if on_directory is not None:
            on_directory(relative)

        try:
            with os.scandir(current) as it:
                entries = list(it)
        except OSError:
            logger.debug("Skipped unreadable folder: %s", current, exc_info=True)
            continue

        for entry in entries:
            child_rel = f"{relative}/{entry.name}" if relative else entry.name
            try:
                is_dir = entry.is_dir(follow_symlinks=follow_symlinks)
            except OSError:
                continue

            if is_dir:
                if rules.is_excluded_dir(entry.name, child_rel):
                    if on_pruned is not None:
                        on_pruned(child_rel)
                    continue
                if not follow_symlinks:
                    try:
                        real = os.path.realpath(entry.path)
                    except OSError:
                        real = entry.path
                    if real in seen_dirs:
                        continue
                    seen_dirs.add(real)
                stack.append((Path(entry.path), child_rel))
                continue

            try:
                if not entry.is_file(follow_symlinks=follow_symlinks):
                    continue
            except OSError:
                continue
            if rules.is_excluded_dir(entry.name, child_rel):
                if on_pruned is not None:
                    on_pruned(child_rel)
                continue

            yield ScanEntry(
                path=Path(entry.path),
                relative=child_rel,
                suffix=os.path.splitext(entry.name)[1].lower(),
            )


def scan_project(
    root: Path,
    rules: ExcludeRules,
    *,
    should_cancel: Callable[[], bool] | None = None,
    on_progress: Callable[[int, str], None] | None = None,
    detect_maps: bool = True,
    collect_other: bool = True,
) -> ScanResult:
    """Scan a project in a single pass for images, JSON configs, and maps."""
    result = ScanResult()
    count = 0

    for entry in iter_files(
        root,
        rules,
        should_cancel=should_cancel,
        on_directory=result.directories.append,
        on_pruned=result.pruned.append,
    ):
        if entry.is_image:
            result.images.append(entry)
        elif entry.is_json:
            result.json_files.append(entry)
            if detect_maps:
                kind = classify_json(entry.path)
                if kind == JSON_KIND_ANIMATION:
                    result.animations.append(entry)
                elif kind == JSON_KIND_MAP:
                    result.maps.append(entry)
                elif kind == JSON_KIND_IMAGE_CONFIG:
                    result.image_configs.append(entry)
        elif collect_other:
            if entry.is_audio:
                result.audio.append(entry)
            elif entry.is_font:
                result.fonts.append(entry)
            else:
                result.other.append(entry)

        count += 1
        if on_progress is not None and count % 64 == 0:
            on_progress(count, entry.relative)

    if should_cancel is not None and should_cancel():
        result.cancelled = True

    result.audio.sort(key=lambda e: e.relative.lower())
    result.animations.sort(key=lambda e: e.relative.lower())
    result.fonts.sort(key=lambda e: e.relative.lower())
    result.image_configs.sort(key=lambda e: e.relative.lower())
    result.images.sort(key=lambda e: e.relative.lower())
    result.json_files.sort(key=lambda e: e.relative.lower())
    result.maps.sort(key=lambda e: e.relative.lower())
    result.other.sort(key=lambda e: e.relative.lower())

    if on_progress is not None:
        on_progress(count, "")

    logger.info(
        "Scan %s: %d files (%d images, %d json, %d maps), %d dirs pruned%s",
        root,
        count,
        len(result.images),
        len(result.json_files),
        len(result.maps),
        len(result.pruned),
        " [cancelled]" if result.cancelled else "",
    )
    return result


class ScanState(IntEnum):
    IDLE = auto()
    RUNNING = auto()
    DONE = auto()
    CANCELLED = auto()
    FAILED = auto()


@dataclass(slots=True)
class ScanProgress:
    files: int = 0
    current: str = ""
    state: ScanState = ScanState.IDLE

    @property
    def running(self) -> bool:
        return self.state is ScanState.RUNNING


class ScanJob:
    """A project scan running in a background daemon thread."""

    def __init__(
        self,
        root: Path,
        rules: ExcludeRules,
        *,
        on_done: Callable[[ScanResult], None] | None = None,
    ) -> None:
        self.root = root
        self.rules = rules
        self._on_done = on_done

        self._thread: threading.Thread | None = None
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._state: ScanState = ScanState.IDLE
        self._files: int = 0
        self._current: str = ""
        self._result: ScanResult | None = None
        self._error: BaseException | None = None
        self._consumed: bool = False

    def start(self) -> bool:
        with self._lock:
            if self._state is ScanState.RUNNING:
                return False
            self._state = ScanState.RUNNING
            self._files = 0
            self._current = ""
            self._result = None
            self._error = None
            self._consumed = False
        self._cancel.clear()

        thread = threading.Thread(
            target=self._run,
            name=f"ply-editor-scan-{self.root.name or 'project'}",
            daemon=True,
        )
        self._thread = thread
        thread.start()
        return True

    def cancel(self) -> None:
        self._cancel.set()

    def shutdown(self, timeout: float = limits.JOIN_TIMEOUT) -> None:
        self.cancel()
        thread = self._thread
        if thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
            if thread.is_alive():
                logger.warning("Scan thread still running after %.1fs", timeout)
        self._thread = None

    @property
    def state(self) -> ScanState:
        with self._lock:
            return self._state

    @property
    def running(self) -> bool:
        return self.state is ScanState.RUNNING

    @property
    def cancel_requested(self) -> bool:
        return self._cancel.is_set()

    @property
    def error(self) -> BaseException | None:
        with self._lock:
            return self._error

    def progress(self) -> ScanProgress:
        with self._lock:
            return ScanProgress(
                files=self._files, current=self._current, state=self._state
            )

    def take_result(self) -> ScanResult | None:
        with self._lock:
            if self._result is None or self._consumed:
                return None
            self._consumed = True
            return self._result

    def _report(self, files: int, current: str) -> None:
        with self._lock:
            self._files = files
            self._current = current

    def _run(self) -> None:
        result: ScanResult | None = None
        error: BaseException | None = None
        try:
            result = scan_project(
                self.root,
                self.rules,
                should_cancel=self._cancel.is_set,
                on_progress=self._report,
            )
        except BaseException as exc:
            error = exc
            logger.exception("Project scan failed: %s", self.root)

        with self._lock:
            self._result = result
            self._error = error
            if error is not None:
                self._state = ScanState.FAILED
            elif result is not None and result.cancelled:
                self._state = ScanState.CANCELLED
            else:
                self._state = ScanState.DONE

        if result is not None and error is None and self._on_done is not None:
            try:
                self._on_done(result)
            except Exception:
                logger.exception("Scan on_done callback failed")


class ScanWorker(plyunit.ServiceUnit):
    """Main-thread coordinator owning ``project.workspace.scanning``."""

    def __init__(self, project: ProjectService) -> None:
        super().__init__("ScanWorker", tags={"service", "scan_worker"})
        self._project: ProjectService = project
        self.active_job: ScanJob | None = None
        self._scan_reason: str | None = None

    @property
    def last_reason(self) -> str | None:
        return self._scan_reason

    def start(self, root: Path, rules: ExcludeRules, *, reason: str = "open") -> None:
        self.cancel(wait=False)
        self.active_job = ScanJob(root, rules)
        self._scan_reason = reason
        self._project.workspace.begin_scan()
        self.active_job.start()

    def cancel(self, *, wait: bool = False) -> None:
        job = self.active_job
        self.active_job = None
        if job is not None:
            if wait:
                job.shutdown()
            else:
                job.cancel()
        if self._project.workspace.scanning:
            self._project.workspace.scanning = False
        if self._project.workspace.load_phase is ProjectLoadPhase.SCANNING:
            self._project.workspace.finish_load()

    def progress(self) -> ScanProgress | None:
        job = self.active_job
        if job is None:
            return None
        return job.progress()

    def poll(self) -> ScanResult | None:
        job = self.active_job
        if job is None or job.cancel_requested:
            return None

        result = job.take_result()
        if result is None:
            if job.state is ScanState.FAILED:
                message = "Project scan failed; check log."
                self._project.ui.set_status(message, status=StatusType.ERROR)
                self.active_job = None
                self._project.workspace.fail_load(message)
            return None

        self.active_job = None
        self._project.workspace.scanning = False
        return result
