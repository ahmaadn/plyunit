"""Subprocess game runner service (skeleton matching REFACTOR.md)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import plyunit

__all__ = ("PlayService",)


class PlayService(plyunit.ServiceUnit):
    """Launch and stop the active project in a separate subprocess."""

    def __init__(self) -> None:
        super().__init__("PlayService", tags={"service", "play"})
        self._process: subprocess.Popen[bytes] | None = None

    @property
    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def start(self, entry_script: Path, *, cwd: Path | None = None) -> None:
        """Start ``entry_script`` in a child process if not already running."""
        if self.is_running:
            return
        self._process = subprocess.Popen(
            ["python", str(entry_script)],
            cwd=str(cwd) if cwd is not None else str(entry_script.parent),
        )

    def stop(self) -> None:
        """Terminate the running game subprocess if present."""
        if self._process is None:
            return
        if self._process.poll() is None:
            self._process.terminate()
        self._process = None
