"""Dataclass handle and entry models for the timers service."""

from __future__ import annotations

from collections.abc import Generator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from ._types import Callback, TimeBase

if TYPE_CHECKING:
    from .service import Timer


@dataclass(frozen=True, slots=True)
class TimerHandle:
    """Handle referencing one active timer in ``Timer``.

    Attributes:
        id: Internal timer ID.
    """

    id: int
    _service: Timer = field(repr=False, compare=False)

    def cancel(self) -> None:
        """Cancel the timer (no-op if already finished/cancelled)."""
        self._service.cancel(self)

    @property
    def is_alive(self) -> bool:
        """True if the timer is still present in the service."""
        return self.id in self._service._entries


@dataclass(frozen=True, slots=True)
class WaitToken:
    """Yielded from a generator given to ``Timer.run``.

    When ``run`` encounters a ``WaitToken``, it schedules a delay and
    resumes the generator when the timer matures.

    Attributes:
        seconds: Delay duration (≥ 0).
        time_base: Time base (``"fixed"``, ``"wall"``, ``"scaled"``).
    """

    seconds: float
    time_base: TimeBase = "fixed"


@dataclass(slots=True)
class CoroutineHandle:
    """Handle for a coroutine run by ``Timer.run``.

    Attributes:
        id: Internal coroutine ID.
    """

    id: int
    _service: Timer = field(repr=False, compare=False)

    def cancel(self) -> None:
        """Cancel the coroutine (close generator + kill pending playable)."""
        self._service.cancel_run(self)

    @property
    def is_alive(self) -> bool:
        """True if the coroutine is still registered and not finished."""
        entry = self._service._coros.get(self.id)
        return entry is not None and entry.alive and not entry.done

    @property
    def done(self) -> bool:
        """True if the coroutine has finished or was already removed."""
        entry = self._service._coros.get(self.id)
        return entry is None or entry.done


@dataclass(slots=True)
class _TimerEntry:
    """Internal record of a single timer entry."""

    remaining: float
    interval: float | None  # None = one-shot
    callback: Callback
    time_base: TimeBase
    count_left: int | None  # None = infinite interval


@dataclass(slots=True)
class _CoroEntry:
    """Internal record of a single coroutine entry."""

    gen: Generator[Any]
    wait_handle: TimerHandle | None = None
    playable: Any | None = None
    alive: bool = True
    done: bool = False


