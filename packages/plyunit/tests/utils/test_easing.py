"""Tests for easing math helpers."""

from __future__ import annotations

import math

import pytest

from plyunit.utils.math import easing


def test_all_easings_endpoints_and_lookup() -> None:
    for name, fn in easing.EASINGS.items():
        assert easing.get_easing(name) is fn
        assert easing.get_easing(name.upper()) is fn
        assert math.isclose(fn(0.0), 0.0, abs_tol=1e-6)
        assert math.isclose(fn(1.0), 1.0, abs_tol=1e-6)
        # Exercise midpoint / branches
        val_lo = fn(0.25)
        val_hi = fn(0.75)
        assert math.isfinite(val_lo) and math.isfinite(val_hi)

    custom = lambda t: t * t  # noqa: E731
    assert easing.get_easing(custom) is custom

    with pytest.raises(ValueError, match="unknown easing"):
        easing.get_easing("does_not_exist")

    # Clamped boundaries for expo and elastic
    assert easing.expo_in(-0.1) == 0.0
    assert easing.expo_out(1.2) == 1.0
    assert easing.expo_in_out(-0.5) == 0.0
    assert easing.expo_in_out(1.5) == 1.0
    assert easing.elastic_out(-0.2) == 0.0
    assert easing.elastic_out(1.2) == 1.0
