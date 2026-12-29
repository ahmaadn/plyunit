"""Template schemas for the text service."""

from __future__ import annotations

from collections.abc import Mapping

type TemplateConfig = Mapping[str, Mapping[str, str | int | float | None]]
"""JSON-compatible template settings, keyed by template name."""
