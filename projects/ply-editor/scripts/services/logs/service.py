"""Ring-buffer log capture service backing the editor ConsolePanel."""

from __future__ import annotations

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass

import plyunit

__all__ = ("DEFAULT_MAX_LOG_ENTRIES", "LogEntry", "LogService")

DEFAULT_MAX_LOG_ENTRIES = 1000


@dataclass(frozen=True, slots=True)
class LogEntry:
    """Single formatted log record stored by :class:`LogService`."""

    timestamp: float
    levelno: int
    level: str
    logger_name: str
    message: str


class _RingBufferHandler(logging.Handler):
    def __init__(self, service: LogService) -> None:
        super().__init__(level=logging.DEBUG)
        self._service = service

    def emit(self, record: logging.LogRecord) -> None:
        try:
            msg = (
                self.format(record)
                if self.formatter is not None
                else record.getMessage()
            )
            self._service.append(
                levelno=record.levelno,
                level=record.levelname,
                logger_name=record.name,
                message=msg,
                timestamp=record.created,
            )
        except Exception:
            self.handleError(record)


class LogService(plyunit.ServiceUnit):
    """Captures Python logging records and subprocess output in a ring buffer."""

    def __init__(self, *, max_entries: int = DEFAULT_MAX_LOG_ENTRIES) -> None:
        super().__init__("LogService", tags={"service", "log"})
        self._max_entries = max(16, max_entries)
        self._entries: deque[LogEntry] = deque(maxlen=self._max_entries)
        self._lock = threading.Lock()
        self._handler: _RingBufferHandler | None = None
        self._attached_logger: logging.Logger | None = None
        self._version: int = 0

    @property
    def version(self) -> int:
        with self._lock:
            return self._version

    def attach_root_logger(self, level: int = logging.DEBUG) -> None:
        """Attach an internal logging handler to the root logger (idempotent)."""
        if self._handler is not None:
            return
        handler = _RingBufferHandler(self)
        handler.setLevel(level)
        root_logger = logging.getLogger()
        root_logger.addHandler(handler)
        self._handler = handler
        self._attached_logger = root_logger

    def detach_logger(self) -> None:
        """Remove the internal handler from the attached logger."""
        if self._handler is not None and self._attached_logger is not None:
            self._attached_logger.removeHandler(self._handler)
        self._handler = None
        self._attached_logger = None

    def append(
        self,
        *,
        levelno: int,
        level: str,
        logger_name: str,
        message: str,
        timestamp: float | None = None,
    ) -> None:
        """Append one entry to the ring buffer (thread-safe)."""
        entry = LogEntry(
            timestamp=time.time() if timestamp is None else timestamp,
            levelno=levelno,
            level=level,
            logger_name=logger_name,
            message=message,
        )
        with self._lock:
            self._entries.append(entry)
            self._version += 1

    def entries(
        self,
        *,
        min_level: int = logging.DEBUG,
        query: str = "",
    ) -> list[LogEntry]:
        """Return buffered entries filtered by minimum level and optional text."""
        needle = query.strip().lower()
        with self._lock:
            snapshot = list(self._entries)
        out: list[LogEntry] = []
        for entry in snapshot:
            if entry.levelno < min_level:
                continue
            if (
                needle
                and needle not in entry.message.lower()
                and needle not in entry.logger_name.lower()
                and needle not in entry.level.lower()
            ):
                continue
            out.append(entry)
        return out

    def clear(self) -> None:
        """Remove all buffered log entries."""
        with self._lock:
            self._entries.clear()
            self._version += 1

    def __len__(self) -> int:
        with self._lock:
            return len(self._entries)
