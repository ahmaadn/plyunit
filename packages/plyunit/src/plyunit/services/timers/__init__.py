"""``Timer`` subpackage."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from ._models import CoroutineHandle, TimerHandle, WaitToken
    from .exceptions import TimerError
    from .service import Timer

__all__ = (
    "CoroutineHandle",
    "Timer",
    "TimerError",
    "TimerHandle",
    "WaitToken",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "Timer": "plyunit.services.timers.service",
        "TimerError": "plyunit.services.timers.exceptions",
        "CoroutineHandle": "plyunit.services.timers._models",
        "TimerHandle": "plyunit.services.timers._models",
        "WaitToken": "plyunit.services.timers._models",
    },
    global_dict=globals(),
    all_exports=__all__,
)
