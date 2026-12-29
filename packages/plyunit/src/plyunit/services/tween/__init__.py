"""Tween service subpackage (property tweens, sequence, parallel)."""

from __future__ import annotations

from typing import TYPE_CHECKING

from plyunit._lazy import create_lazy_loader

if TYPE_CHECKING:
    from plyunit.utils.math.easing import EASINGS, get_easing

    from ._tween import (
        ParallelTween,
        SequenceTween,
        TransformTween,
        Tween,
    )
    from .exceptions import TweenError
    from .service import TweenAnimation

__all__ = (
    "EASINGS",
    "ParallelTween",
    "SequenceTween",
    "TransformTween",
    "Tween",
    "TweenAnimation",
    "TweenError",
    "get_easing",
)

__getattr__, __dir__ = create_lazy_loader(
    package_name=__name__,
    lazy_modules={
        "TweenAnimation": "plyunit.services.tween.service",
        "TweenError": "plyunit.services.tween.exceptions",
        "ParallelTween": "plyunit.services.tween._tween",
        "SequenceTween": "plyunit.services.tween._tween",
        "TransformTween": "plyunit.services.tween._tween",
        "Tween": "plyunit.services.tween._tween",
        "EASINGS": "plyunit.utils.math.easing",
        "get_easing": "plyunit.utils.math.easing",
    },
    global_dict=globals(),
    all_exports=__all__,
)
