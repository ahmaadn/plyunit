"""Pure scan result types shared across core and services."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Final

from scripts.core import limits

__all__ = (
    "JSON_KIND_ANIMATION",
    "JSON_KIND_IMAGE_CONFIG",
    "JSON_KIND_MAP",
    "JSON_KIND_OTHER",
    "JSONKind",
    "ScanEntry",
    "ScanResult",
)

JSONKind = str

JSON_KIND_MAP: Final[str] = "map"
JSON_KIND_ANIMATION: Final[str] = "animation"
JSON_KIND_IMAGE_CONFIG: Final[str] = "image_config"
JSON_KIND_OTHER: Final[str] = "other"


@dataclass(slots=True)
class ScanEntry:
    """One file found by a project scan."""

    path: Path
    relative: str
    suffix: str

    @property
    def is_image(self) -> bool:
        return self.suffix in limits.IMAGE_EXTENSIONS

    @property
    def is_json(self) -> bool:
        return self.suffix == limits.MAP_SUFFIX

    @property
    def is_font(self) -> bool:
        return self.suffix in limits.FONT_EXTENSIONS

    @property
    def is_audio(self) -> bool:
        return self.suffix in limits.AUDIO_EXTENSIONS


@dataclass(slots=True)
class ScanResult:
    """Result of one project scan pass."""

    audio: list[ScanEntry] = field(default_factory=list)
    animations: list[ScanEntry] = field(default_factory=list)
    fonts: list[ScanEntry] = field(default_factory=list)
    images: list[ScanEntry] = field(default_factory=list)
    image_configs: list[ScanEntry] = field(default_factory=list)
    json_files: list[ScanEntry] = field(default_factory=list)
    maps: list[ScanEntry] = field(default_factory=list)
    other: list[ScanEntry] = field(default_factory=list)
    directories: list[str] = field(default_factory=list)
    pruned: list[str] = field(default_factory=list)
    cancelled: bool = False

    @property
    def file_count(self) -> int:
        return (
            len(self.images)
            + len(self.json_files)
            + len(self.other)
            + len(self.fonts)
            + len(self.audio)
        )
