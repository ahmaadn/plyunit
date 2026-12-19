"""Editor clipboard service (skeleton matching REFACTOR.md)."""

from __future__ import annotations

from typing import Any

import plyunit

__all__ = ("ClipboardService",)


class ClipboardService(plyunit.ServiceUnit):
    """Stores serialized editor payloads for copy/paste/duplicate operations."""

    def __init__(self) -> None:
        super().__init__("ClipboardService", tags={"service", "clipboard"})
        self._payload: dict[str, Any] | None = None

    @property
    def has_content(self) -> bool:
        return self._payload is not None

    def set_payload(self, payload: dict[str, Any]) -> None:
        self._payload = dict(payload)

    def get_payload(self) -> dict[str, Any] | None:
        return dict(self._payload) if self._payload is not None else None

    def clear(self) -> None:
        self._payload = None
