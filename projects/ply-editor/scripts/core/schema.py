"""Declarative schema metadata for inspector generation."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated, Any, get_args, get_origin, get_type_hints

__all__ = ("Editable", "FieldSpec", "iter_editable")


@dataclass(frozen=True, slots=True)
class Editable:
    """Metadata describing a field that may be edited in an inspector."""

    label: str | None = None
    kind: str | None = None
    min: float | None = None
    max: float | None = None
    speed: float = 1.0


@dataclass(frozen=True, slots=True)
class FieldSpec:
    """Resolved inspector descriptor for a single component field."""

    name: str
    py_type: Any
    meta: Editable

    @property
    def label(self) -> str:
        return self.meta.label or self.name.replace("_", " ").title()


def iter_editable(component_type: type) -> Iterator[FieldSpec]:
    """Yield :class:`FieldSpec` entries for ``Annotated[..., Editable(...)]`` fields."""
    hints: dict[str, Any] = get_type_hints(component_type, include_extras=True)
    for name, hint in hints.items():
        if get_origin(hint) is not Annotated:
            continue
        base, *extras = get_args(hint)
        meta = next((e for e in extras if isinstance(e, Editable)), None)
        if meta is None:
            continue
        yield FieldSpec(name=name, py_type=base, meta=meta)
