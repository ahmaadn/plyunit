"""Font Awesome 6 icon constants and aligned icon-slot label helpers."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from types import MappingProxyType

from imgui_bundle import icons_fontawesome_6 as fa, imgui

from scripts.core.models.document import DocumentKind
from scripts.core.models.file_tree_types import FileKind
from scripts.ui.framework.text_utils import text_width

DEFAULT_GAP = "  "
TextWidth = Callable[[str], float]
FontKey = Callable[[], float]

FILE = fa.ICON_FA_FILE
FILE_CODE = fa.ICON_FA_FILE_CODE
FILE_TEXT = fa.ICON_FA_FILE_LINES
FILE_IMAGE = fa.ICON_FA_FILE_IMAGE
FILE_AUDIO = fa.ICON_FA_FILE_AUDIO
FILE_VIDEO = fa.ICON_FA_FILE_VIDEO
FILE_UNKNOWN = fa.ICON_FA_FILE_CIRCLE_QUESTION

MAP = fa.ICON_FA_MAP
IMAGE = fa.ICON_FA_IMAGE
FILM = fa.ICON_FA_FILM
FONT = fa.ICON_FA_FONT

FOLDER = fa.ICON_FA_FOLDER
FOLDER_OPEN = fa.ICON_FA_FOLDER_OPEN
FOLDER_EXPLORER = fa.ICON_FA_COPY

ERROR = fa.ICON_FA_CIRCLE_XMARK
INFO = fa.ICON_FA_CIRCLE_INFO
SUCCESS = fa.ICON_FA_CIRCLE_CHECK
WARNING = fa.ICON_FA_TRIANGLE_EXCLAMATION

ADD = fa.ICON_FA_PLUS
CLOSE = fa.ICON_FA_XMARK
COPY = fa.ICON_FA_COPY
DELETE = fa.ICON_FA_TRASH
EDIT = fa.ICON_FA_PEN
PASTE = fa.ICON_FA_PASTE
REDO = fa.ICON_FA_ROTATE_RIGHT
REFRESH = fa.ICON_FA_ARROWS_ROTATE
SAVE = fa.ICON_FA_FLOPPY_DISK
SEARCH = fa.ICON_FA_MAGNIFYING_GLASS
SETTINGS = fa.ICON_FA_GEAR
SUN = fa.ICON_FA_SUN
MOON = fa.ICON_FA_MOON
UNDO = fa.ICON_FA_ROTATE_LEFT

PLAY = fa.ICON_FA_PLAY
PAUSE = fa.ICON_FA_PAUSE
STOP = fa.ICON_FA_STOP
STEP_BACKWARD = fa.ICON_FA_BACKWARD_STEP
STEP_FORWARD = fa.ICON_FA_FORWARD_STEP
LOOP = fa.ICON_FA_REPEAT
ONION_SKIN = fa.ICON_FA_LAYER_GROUP
CROSSHAIR = fa.ICON_FA_CROSSHAIRS
CHECKERBOARD = fa.ICON_FA_BORDER_ALL
DUPLICATE = fa.ICON_FA_CLONE
SPEED = fa.ICON_FA_GAUGE_HIGH
CLOCK = fa.ICON_FA_CLOCK

BRUSH = fa.ICON_FA_PAINTBRUSH
ERASER = fa.ICON_FA_ERASER
FILL = fa.ICON_FA_FILL_DRIP
RECT = fa.ICON_FA_SQUARE
EYEDROPPER = fa.ICON_FA_EYE_DROPPER
MARQUEE = fa.ICON_FA_VECTOR_SQUARE
POINTER = fa.ICON_FA_ARROW_POINTER
EYE = fa.ICON_FA_EYE
EYE_SLASH = fa.ICON_FA_EYE_SLASH
SHIELD = fa.ICON_FA_SHIELD_HALVED
SORT = fa.ICON_FA_ARROW_DOWN_WIDE_SHORT
CUBE = fa.ICON_FA_CUBE
GRID = fa.ICON_FA_BORDER_NONE
ORIGIN = fa.ICON_FA_PLUS_MINUS
TAG = fa.ICON_FA_TAG

ICON_PACKS = {
    "file": FILE,
    "file-code": FILE_CODE,
    "file-text": FILE_TEXT,
    "file-image": FILE_IMAGE,
    "file-audio": FILE_AUDIO,
    "file-video": FILE_VIDEO,
    "file-unknown": FILE_UNKNOWN,
    "map": MAP,
    "image": IMAGE,
    "film": FILM,
    "font": FONT,
    "folder": FOLDER,
    "folder-open": FOLDER_OPEN,
    "error": ERROR,
    "info": INFO,
    "success": SUCCESS,
    "warning": WARNING,
    "add": ADD,
    "close": CLOSE,
    "copy": COPY,
    "delete": DELETE,
    "edit": EDIT,
    "paste": PASTE,
    "redo": REDO,
    "refresh": REFRESH,
    "save": SAVE,
    "search": SEARCH,
    "settings": SETTINGS,
    "sun": SUN,
    "moon": MOON,
    "undo": UNDO,
    "play": PLAY,
    "pause": PAUSE,
    "stop": STOP,
    "step-backward": STEP_BACKWARD,
    "step-forward": STEP_FORWARD,
    "loop": LOOP,
    "onion-skin": ONION_SKIN,
    "crosshair": CROSSHAIR,
    "checkerboard": CHECKERBOARD,
    "duplicate": DUPLICATE,
    "speed": SPEED,
    "clock": CLOCK,
}

DEFAULT_FILE_ICON = FILE_UNKNOWN
DEFAULT_DOCUMENT_ICON = FILE

FILE_KIND_ICONS: Mapping[FileKind, str] = MappingProxyType({
    FileKind.IMAGE: FILE_IMAGE,
    FileKind.MAP: MAP,
    FileKind.ANIMATION: FILM,
    FileKind.SIDECAR: FILE_CODE,
    FileKind.OTHER: FILE_UNKNOWN,
    FileKind.FONT: FONT,
    FileKind.AUDIO: FILE_AUDIO,
})

DOCUMENT_KIND_ICONS: Mapping[DocumentKind, str] = MappingProxyType({
    DocumentKind.MAP: MAP,
    DocumentKind.IMAGE: IMAGE,
    DocumentKind.ANIMATION: FILM,
})

EXTENSION_ICONS: Mapping[str, str] = MappingProxyType({
    "txt": FILE_TEXT,
    "md": FILE_TEXT,
    "log": FILE_TEXT,
    "csv": FILE_TEXT,
    "json": FILE_CODE,
    "xml": FILE_CODE,
    "yaml": FILE_CODE,
    "yml": FILE_CODE,
    "toml": FILE_CODE,
    "ini": FILE_CODE,
    "cfg": FILE_CODE,
    "py": FILE_CODE,
    "png": FILE_IMAGE,
    "jpg": FILE_IMAGE,
    "jpeg": FILE_IMAGE,
    "bmp": FILE_IMAGE,
    "gif": FILE_IMAGE,
    "webp": FILE_IMAGE,
    "wav": FILE_AUDIO,
    "ogg": FILE_AUDIO,
    "mp3": FILE_AUDIO,
    "flac": FILE_AUDIO,
    "mp4": FILE_VIDEO,
    "webm": FILE_VIDEO,
    "avi": FILE_VIDEO,
    "mov": FILE_VIDEO,
    "ttf": FONT,
    "otf": FONT,
    "woff": FONT,
    "woff2": FONT,
})


class IconSlot:
    """Builds labels whose text always starts at the same X position."""

    def __init__(self) -> None:
        self._slot_widths: dict[float, float] = {}
        self._paddings: dict[tuple[float, str | None], str] = {}

    def clear_cache(self) -> None:
        self._slot_widths.clear()
        self._paddings.clear()

    def label(self, icon: str | None, text: str, *, gap: str = DEFAULT_GAP) -> str:
        glyph = icon if icon is not None else ""
        text = text.strip()
        if not text:
            return glyph
        return f"{glyph}{self.padding(icon)}{gap}{text}"

    def padding(self, icon: str | None) -> str:
        font_key = imgui.get_font_size()
        cache_key = (font_key, icon)
        padding = self._paddings.get(cache_key)
        if padding is None:
            padding = self._compute_padding(font_key, icon)
            self._paddings[cache_key] = padding
        return padding

    def _slot_width(self, font_key: float) -> float:
        width = self._slot_widths.get(font_key)
        if width is None:
            width = max(text_width(_icon) for _icon in ICON_PACKS.values())
            self._slot_widths[font_key] = width
        return width

    def _compute_padding(self, font_key: float, icon: str | None) -> str:
        space_width = text_width(" ")
        if space_width <= 0:
            return ""
        used = text_width(icon) if icon is not None else 0.0
        missing = self._slot_width(font_key) - used
        return " " * max(0, round(missing / space_width))


_DEFAULT_SLOT = IconSlot()


def with_icon(icon: str | None, text: str, *, gap: str = DEFAULT_GAP) -> str:
    if icon is not None:
        icon = icon.strip()
    if not icon:
        icon = None
    return _DEFAULT_SLOT.label(icon, text, gap=gap)


def clear_icon_cache() -> None:
    _DEFAULT_SLOT.clear_cache()


def icon_for_file_kind(kind: FileKind) -> str:
    return FILE_KIND_ICONS.get(kind, DEFAULT_FILE_ICON)


def icon_for_document_kind(kind: DocumentKind) -> str:
    return DOCUMENT_KIND_ICONS.get(kind, DEFAULT_DOCUMENT_ICON)


def icon_for_extension(extension: str) -> str:
    return EXTENSION_ICONS.get(extension.lower().lstrip("."), DEFAULT_FILE_ICON)


def icon_for_path(path: Path, kind: FileKind | None = None) -> str:
    if kind is not None and kind is not FileKind.OTHER:
        return icon_for_file_kind(kind)
    return icon_for_extension(path.suffix)


def folder_icon(*, is_open: bool) -> str:
    return FOLDER_OPEN if is_open else FOLDER
