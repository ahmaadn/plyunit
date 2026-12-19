from __future__ import annotations

import sys
from pathlib import Path
from typing import Annotated

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.schema import Editable, iter_editable  # noqa: E402


class _SampleComponent:
    speed: Annotated[float, Editable(min=0.0, max=10.0, speed=0.1)] = 1.0
    enabled: Annotated[bool, Editable(label="Active")] = True
    internal_counter: int = 0


def test_iter_editable_extracts_annotated_fields_only() -> None:
    specs = list(iter_editable(_SampleComponent))
    assert [s.name for s in specs] == ["speed", "enabled"]
    assert specs[0].py_type is float
    assert specs[0].label == "Speed"
    assert specs[0].meta.max == 10.0
    assert specs[1].py_type is bool
    assert specs[1].label == "Active"
