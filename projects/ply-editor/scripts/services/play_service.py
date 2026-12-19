"""Subprocess game runner service with non-blocking log capture."""

from __future__ import annotations

import logging
import subprocess
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING

import plyunit

if TYPE_CHECKING:
    from scripts.services.log_service import LogService

__all__ = ("PlayService",)

logger = logging.getLogger(__name__)


class PlayService(plyunit.ServiceUnit):
    """Launch and stop the active project in a separate subprocess."""

    def __init__(self, log_service: LogService | None = None) -> None:
        super().__init__("PlayService", tags={"service", "play"})
        self._log_service = log_service
        self._process: subprocess.Popen[str] | None = None
        self._readers: list[threading.Thread] = []
        self._last_exit_code: int | None = None

    def bind_log_service(self, log_service: LogService) -> None:
        self._log_service = log_service

    @property
    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    @property
    def last_exit_code(self) -> int | None:
        return self._last_exit_code

    def _emit_log(self, levelno: int, level: str, message: str) -> None:
        if self._log_service is not None:
            self._log_service.append(
                levelno=levelno,
                level=level,
                logger_name="play",
                message=message,
            )
        else:
            logger.log(levelno, "[play] %s", message)

    def _pump_stream(self, stream: object, levelno: int, level: str) -> None:
        readline = getattr(stream, "readline", None)
        if not callable(readline):
            return
        try:
            while True:
                line = readline()
                if not line:
                    break
                text = str(line).rstrip("\r\n")
                if text:
                    self._emit_log(levelno, level, text)
        except Exception:
            logger.debug("Play stream reader stopped", exc_info=True)

    def start(self, entry_script: Path, *, cwd: Path | None = None) -> bool:
        """Start ``entry_script`` in a child process if not already running."""
        if self.is_running:
            return False
        if not entry_script.is_file():
            self._emit_log(
                logging.WARNING,
                "WARNING",
                f"Cannot play: entry script not found: {entry_script}",
            )
            return False

        work_dir = cwd if cwd is not None else entry_script.parent
        try:
            proc = subprocess.Popen(
                [sys.executable, str(entry_script)],
                cwd=str(work_dir),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                bufsize=1,
            )
        except OSError as exc:
            self._emit_log(
                logging.ERROR,
                "ERROR",
                f"Failed to start game process: {exc}",
            )
            return False

        self._process = proc
        self._last_exit_code = None
        self._readers = []
        if proc.stdout is not None:
            t_out = threading.Thread(
                target=self._pump_stream,
                args=(proc.stdout, logging.INFO, "INFO"),
                name="ply-editor-play-stdout",
                daemon=True,
            )
            t_out.start()
            self._readers.append(t_out)
        if proc.stderr is not None:
            t_err = threading.Thread(
                target=self._pump_stream,
                args=(proc.stderr, logging.ERROR, "ERROR"),
                name="ply-editor-play-stderr",
                daemon=True,
            )
            t_err.start()
            self._readers.append(t_err)

        self._emit_log(
            logging.INFO, "INFO", f"Started {entry_script.name} (pid={proc.pid})"
        )
        return True

    def poll_status(self) -> int | None:
        """Check whether a running subprocess exited; return exit code if finished."""
        if self._process is None:
            return None
        code = self._process.poll()
        if code is None:
            return None
        self._last_exit_code = code
        readers = list(self._readers)
        self._process = None
        self._readers.clear()
        for reader in readers:
            reader.join(timeout=0.2)
        levelno = logging.INFO if code == 0 else logging.WARNING
        level = "INFO" if code == 0 else "WARNING"
        self._emit_log(levelno, level, f"Process exited with code {code}")
        return code

    def stop(self) -> None:
        """Terminate the running game subprocess if present."""
        proc = self._process
        if proc is None:
            return
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=2.0)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=2.0)
                except subprocess.TimeoutExpired:
                    logger.warning("Killed game process pid=%s did not exit", proc.pid)
        self._last_exit_code = proc.poll()
        readers = list(self._readers)
        self._process = None
        self._readers.clear()
        for reader in readers:
            reader.join(timeout=0.2)
        self._emit_log(logging.INFO, "INFO", "Stopped game process")

    def toggle(self, entry_script: Path, *, cwd: Path | None = None) -> bool:
        """Stop if running, otherwise start ``entry_script``. Returns running state."""
        if self.is_running:
            self.stop()
            return False
        return self.start(entry_script, cwd=cwd)
