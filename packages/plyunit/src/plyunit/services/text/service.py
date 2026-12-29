"""Raylib text service — fonts, templates, shaping cache, and UBR rendering."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Self, cast

import raylib as rl

from plyunit.core.types import ColorType
from plyunit.core.units.service_unit import ServiceUnit
from plyunit.handler import Font, Image
from plyunit.native import load_buffer
from plyunit.utils.io import load_disk, read_json
from plyunit.utils.text import bstr

from ._cache import ShapeCache
from ._models import ShapedText, TemplateText
from ._types import ShapeKey
from ._utils import resolve_spacing, validate_font_size
from .exceptions import TextError
from .schemas import TemplateConfig

if TYPE_CHECKING:
    from plyunit.core.app import App


__all__ = ("Text", "shape_glyphs")

logger = logging.getLogger(__name__)

_PNG_SUFFIX = ".png"

type ConfigReader = Callable[[str], Mapping[str, object] | None]
type Quad = tuple[
    tuple[float, float], tuple[float, float], tuple[float, float, float, float]
]  # (offset_xy, size_wh, uv_rect)


def _font_is_valid(font: rl.Font | None) -> bool:
    """Check the metrics and atlas needed for safe glyph access."""
    return (
        font is not None
        and font.baseSize > 0
        and font.glyphCount > 0
        and font.texture.id > 0
        and font.texture.width > 0
        and font.texture.height > 0
        and rl.IsFontValid(font)
    )


@dataclass(slots=True)
class _QuadBuffer:
    """Accumulates per-glyph offsets, sizes and UVs directly into NativeBuffers."""

    offsets: object
    sizes: object
    uvs: object

    @classmethod
    def create(cls, capacity: int) -> _QuadBuffer:
        nb = load_buffer().NativeBuffer
        cap = max(capacity, 8)
        return cls(
            offsets=nb.empty_resizable("f32", cols=2, capacity=cap),
            sizes=nb.empty_resizable("f32", cols=2, capacity=cap),
            uvs=nb.empty_resizable("f32", cols=4, capacity=cap),
        )

    def add(self, quad: Quad) -> None:
        """Append one glyph quad directly into Rust backing storage."""
        offset, size, uv = quad
        self.offsets.push_2(offset[0], offset[1])  # type: ignore[attr-defined]
        self.sizes.push_2(size[0], size[1])  # type: ignore[attr-defined]
        self.uvs.push_4(uv[0], uv[1], uv[2], uv[3])  # type: ignore[attr-defined]


def _glyph_index(font: rl.Font, ch: str, glyph_index_cache: dict[int, int]) -> int:
    """Look up a glyph index through the per-font cache."""
    codepoint = ord(ch)
    glyph_idx = glyph_index_cache.get(codepoint)
    if glyph_idx is None:
        glyph_idx = rl.GetGlyphIndex(font, codepoint)
        glyph_index_cache[codepoint] = glyph_idx
    if not 0 <= glyph_idx < font.glyphCount:
        glyph_index_cache.pop(codepoint, None)
        raise ValueError(f"invalid glyph index {glyph_idx} for U+{codepoint:04X}")
    return glyph_idx


def _glyph_quad(
    font: rl.Font, glyph_idx: int, pen: tuple[float, float], scale: float
) -> Quad:
    """Compute offset, size and UV rect of one glyph at the pen position."""
    rec = font.recs[glyph_idx]
    glyph = font.glyphs[glyph_idx]
    tex_w = float(font.texture.width)
    tex_h = float(font.texture.height)
    padding = font.glyphPadding
    offset = (
        pen[0] + (glyph.offsetX - padding) * scale,
        pen[1] + (glyph.offsetY - padding) * scale,
    )
    size = ((rec.width + 2 * padding) * scale, (rec.height + 2 * padding) * scale)
    uv = (
        (rec.x - padding) / tex_w,
        (rec.y - padding) / tex_h,
        (rec.x + rec.width + padding) / tex_w,
        (rec.y + rec.height + padding) / tex_h,
    )
    return offset, size, uv


def _glyph_advance(font: rl.Font, glyph_idx: int, scale: float) -> float:
    """Horizontal pen advance of a glyph (falls back to its rect width)."""
    glyph = font.glyphs[glyph_idx]
    advance = glyph.advanceX if glyph.advanceX != 0 else font.recs[glyph_idx].width
    return advance * scale


def shape_glyphs(
    font: Font,
    text: str,
    font_size: int,
    spacing: float,
    glyph_index_cache: dict[int, int],
) -> ShapedText:
    """Compute position/size/UV for each visible glyph in ``text``.

    Deterministic given the font; only ``glyph_index_cache`` is mutated, as a
    memo of codepoint → glyph index lookups.

    Args:
        font: Font handle returned by this adapter's text service.
        text: String to shape; ``"\\n"`` starts a new line.
        font_size: Target font size in pixels.
        spacing: Extra pixels between glyphs on a line.
        glyph_index_cache: Per-font codepoint → glyph index memo.

    Returns:
        ShapedText: Glyph quads relative to the pen origin ``(0, 0)``.
    """
    if not isinstance(font, Font):
        raise TypeError("expected a raylib Font handle")
    raw = font.raw_font
    if raw is None or not font._valid or not _font_is_valid(raw):
        raise ValueError("cannot shape text with an invalid font")
    validate_font_size(font_size)
    spacing = resolve_spacing(spacing, None, font_size)
    scale = font_size / font.base_size
    line_height = float(font_size)
    pen_x, pen_y, max_width = 0.0, 0.0, 0.0
    line_has_character = False
    quads = _QuadBuffer.create(len(text))

    for ch in text.replace("\r\n", "\n").replace("\r", "\n"):
        if ch == "\n":
            max_width = max(max_width, pen_x)
            pen_x, pen_y = 0.0, pen_y + line_height
            line_has_character = False
            continue

        if line_has_character:
            pen_x += spacing
        glyph_idx = _glyph_index(raw, ch, glyph_index_cache)
        if ch not in (" ", "\t"):
            quads.add(_glyph_quad(raw, glyph_idx, (pen_x, pen_y), scale))
        pen_x += _glyph_advance(raw, glyph_idx, scale)
        line_has_character = True

    return ShapedText(
        offsets_xy=quads.offsets.freeze(),  # type: ignore[attr-defined]
        sizes_wh=quads.sizes.freeze(),  # type: ignore[attr-defined]
        uv_rects=quads.uvs.freeze(),  # type: ignore[attr-defined]
        texture=font.texture,
        total_width=max(max_width, pen_x),
        total_height=pen_y + line_height,
    )


def _load_font_resource(
    path: str,
    color_key: ColorType | None,
    first_char: int | None,
) -> rl.Font:
    """Load a font uniformly from memory, releasing bitmap-image memory."""

    suffix = Path(path).suffix.lower()
    with load_disk(path) as data:
        if suffix != _PNG_SUFFIX:
            font = rl.LoadFontFromMemory(
                bstr(suffix), data, len(data), 32, rl.ffi.NULL, 0
            )
            del data
            return font
        if color_key is None or first_char is None:
            raise ValueError(
                f"bitmap font {path!r} requires explicit color_key and first_char"
            )
        font_image = Image.from_memory(data, suffix)
    del data
    try:
        if not rl.IsImageValid(font_image.raw_image):
            raise OSError(f"failed to load bitmap font image {path!r}")
        return rl.LoadFontFromImage(font_image.raw_image, color_key, first_char)
    finally:
        rl.UnloadImage(font_image.raw_image)


class Text(ServiceUnit):
    """Text service (raylib): fonts, templates, shaping cache and drawing.

    The raylib default font is fetched lazily, so constructing the service
    does not require an initialized window/GL context. ``push``/``render``
    and ``measure`` share the shaping cache.
    """

    def __init__(
        self, tags: set[str] | None = None, config_reader: ConfigReader = read_json
    ) -> None:
        """Initialize the text service.

        Args:
            tags: Extra tags added to the service unit's tag set.
            config_reader: Callable that reads a config file path into a
                mapping (``None`` on failure); injectable for tests.
            renderer: Rendering port; omitted to resolve ``@Renderer`` on demand.
        """
        super().__init__("Text", tags={"service", "text"} | (tags or set()))
        self._config_reader = config_reader
        self._fonts: dict[str, Font] = {}
        self._font_generation = 0
        self._glyph_index_caches: dict[str, dict[int, int]] = {}
        self._templates: dict[str, TemplateText] = {}
        self._selected_template_name: str | None = None
        self._shape_cache = ShapeCache()

    def __getitem__(self, item: str) -> Self:
        """Select a template on this service; do not treat the result as a view."""
        self.get_template(item)
        self._selected_template_name = item
        return self

    def load(self, config_path: str | Path) -> None:
        """Load fonts and templates from a JSON config file.

        Args:
            config_path: Path to a config with optional ``fonts`` and
                ``templates`` sections.
        """
        config = self._config_reader(str(config_path))
        if not config:
            logger.error("Failed to load config from '%s'", config_path)
            return
        fonts = config.get("fonts", {})
        templates = config.get("templates", {})
        if not isinstance(fonts, Mapping) or not isinstance(templates, Mapping):
            raise ValueError("text config fonts and templates must be mappings")
        self._load_fonts(fonts)
        self.load_templates(cast(TemplateConfig, templates))

    def _load_fonts(self, fonts: Mapping[str, object]) -> None:
        """Load every font entry of a config ``fonts`` section."""
        for font_name, font_data in fonts.items():
            if not isinstance(font_data, Mapping):
                raise ValueError(f"font config {font_name!r} must be a mapping")
            path = font_data.get("path")
            if not path:
                logger.warning(
                    "Font '%s' is missing 'path' in config. Skipping.", font_name
                )
                continue
            raw_ck = font_data.get("color_key")
            color_key = cast(ColorType, tuple(raw_ck)) if raw_ck is not None else None
            raw_fc = font_data.get("first_char")
            first_char = int(raw_fc) if raw_fc is not None else None
            self.load_font(font_name, path, color_key=color_key, first_char=first_char)

    def load_font(
        self,
        name: str,
        path: str | Path,
        color_key: ColorType | None = None,
        first_char: int | None = None,
    ) -> Font:
        """Load a font from a path (.ttf/.otf or .png) and return it.

        Args:
            name: Name to register the font under; ``"default"`` is reserved.
            path: Font file path.
            color_key: Key color for bitmap (.png) fonts.
            first_char: First codepoint of bitmap (.png) fonts.

        Returns:
            The loaded handle, or the borrowed default when the name is reserved.

        Raises:
            OSError: If loading fails or raylib returns its default-font fallback.
            ValueError: If an existing font handle has been released.
        """
        if name == "default":
            logger.error(
                "Font name '%s' is reserved for raylib's built-in font and "
                "cannot be used in config. Skipping load.",
                "default",
            )
            return self._default_font()

        raw = _load_font_resource(str(path), color_key, first_char)
        default = rl.GetFontDefault()
        if default.texture.id > 0 and raw.texture.id == default.texture.id:
            raise OSError(
                f"failed to load font {name!r} from {str(path)!r}; "
                "raylib returned the default font"
            )
        if not _font_is_valid(raw):
            rl.UnloadFont(raw)
            raise OSError(f"failed to load font {name!r} from {str(path)!r}")

        try:
            font = self._wrap_font(name, raw)
            previous = self._fonts.get(name)
            if previous is not None and previous.raw_font is not None:
                rl.UnloadFont(previous.raw_font)
        except BaseException:
            rl.UnloadFont(raw)
            raise

        if previous is not None:
            previous.raw_font = None
            previous._valid = False
        self._fonts[name] = font
        self._glyph_index_caches.pop(name, None)
        self._shape_cache.clear()
        logger.debug("Loaded font '%s' from '%s'", name, path)
        return font

    def get_font(self, name: str = "default") -> Font:
        """Return a named font handle, falling back lazily to the default font.

        Args:
            name: Font name, independent of the selected text template.

        Returns:
            A borrowed handle managed by this text service.

        Raises:
            RuntimeError: If the default font is unavailable before window setup.
        """
        return self._resolve(name)[1]

    def _wrap_font(self, name: str, raw: rl.Font) -> Font:
        """Create a handle with a unique logical identity for its borrowed atlas."""
        self._font_generation += 1
        return Font.from_raw(
            raw,
            texture_id=f"font:{id(self)}:{name}:{self._font_generation}",
        )

    def unload_fonts(self) -> None:
        """Release owned fonts and caches after queued text has been rendered.

        Every font is attempted. Failed unloads remain tracked for retry; the
        built-in default is only forgotten, never passed to ``UnloadFont``.
        """
        self._glyph_index_caches.clear()
        self._shape_cache.clear()
        errors: list[Exception] = []
        for name, font in list(self._fonts.items()):
            try:
                if name != "default" and font.raw_font is not None:
                    rl.UnloadFont(font.raw_font)
            except Exception as exc:
                errors.append(exc)
                continue
            font.raw_font = None
            font._valid = False
            del self._fonts[name]
        if errors:
            raise ExceptionGroup("failed to unload fonts", errors)

    def _has_font(self, name: str) -> bool:
        """Return whether ``name`` is the default font or a loaded font."""
        return name == "default" or name in self._fonts

    def _default_font(self) -> Font:
        """Fetch a usable borrowed default font without caching pre-window results."""
        font = self._fonts.get("default")
        if font is None or not font._valid or not _font_is_valid(font.raw_font):
            self._glyph_index_caches.pop("default", None)
            self._shape_cache.clear()
            if font is not None:
                font.raw_font = None
                font._valid = False
                del self._fonts["default"]
            raw = rl.GetFontDefault()
            if not _font_is_valid(raw):
                raise RuntimeError(
                    "raylib default font is unavailable; initialize the window first"
                )
            font = self._wrap_font("default", raw)
            self._fonts["default"] = font
        return font

    def _resolve(self, name: str) -> tuple[str, Font]:
        """Resolve a name without fetching the default when a custom font exists."""
        if name != "default":
            font = self._fonts.get(name)
            if font is not None:
                if not font._valid or not _font_is_valid(font.raw_font):
                    raise ValueError(f"font {name!r} is invalid")
                return name, font
            logger.warning("Font '%s' not found. Using the default font.", name)
        return "default", self._default_font()

    def on_detach(self, app: App) -> None:
        """Release font resources before the owning app closes its window."""
        self.unload_fonts()

    def destroy(self) -> None:
        """Release fonts even if the service was never attached to an app."""
        self.unload_fonts()
        super().destroy()

    def load_templates(self, templates: TemplateConfig) -> None:
        """Load templates from a ``{name: {font, spacing, size}}`` mapping."""
        for template_name, data in templates.items():
            gap = data.get("spacing")
            size = data.get("size")
            if size is None:
                raise ValueError(f"template {template_name!r} size must be an integer")
            font_name = data.get("font")
            if not font_name:
                raise ValueError(f"template {template_name!r} must specify 'font'")
            self.set_template(
                template_name,
                str(font_name),
                size=int(size),
                spacing=None if gap is None else float(gap),
            )

    def set_template(
        self,
        template_name: str,
        font_name: str,
        *,
        size: int,
        spacing: float | None = None,
    ) -> None:
        """Set or override template ``template_name``. Always creates a new instance."""
        validate_font_size(size)
        gap = None if spacing is None else resolve_spacing(spacing, None, size)
        if not self._has_font(font_name):
            logger.warning(
                "Font '%s' is not loaded. Using the default until it is loaded.",
                font_name,
            )

        if template_name in self._templates:
            logger.warning("Template '%s' already exists. Overwriting.", template_name)

        self._templates[template_name] = TemplateText(
            font_name=font_name, spacing=gap, font_size=size
        )
        logger.debug("Set template '%s' with font '%s'", template_name, font_name)

    def get_template(self, template_name: str) -> TemplateText:
        """Get a template by name."""
        template = self._templates.get(template_name)
        if template is None:
            raise TextError(f"Template {template_name!r} not found")
        return template

    def _current_template(self) -> TemplateText:
        """Return the currently selected template or raise ``TextError``."""
        if self._selected_template_name is None:
            raise TextError("No text template selected; call set_template() first")
        return self.get_template(self._selected_template_name)

    def shape(
        self, text: str, font_size: int | None = None, spacing: float | None = None
    ) -> ShapedText:
        """Return cached, read-only glyph quads for the currently selected template."""
        template = self._current_template()
        return self.shape_for(
            text,
            font_name=template.font_name,
            font_size=template.font_size if font_size is None else font_size,
            spacing=resolve_spacing(
                spacing,
                template.spacing,
                validate_font_size(
                    template.font_size if font_size is None else font_size
                ),
            ),
        )

    def shape_for(
        self,
        text: str,
        *,
        template_name: str | None = None,
        font_name: str | None = None,
        font: Font | None = None,
        font_size: float | None = None,
        spacing: float | None = None,
    ) -> ShapedText:
        """Stateless shaping via shared ``_shape_cache``."""
        tpl = self.get_template(template_name) if template_name is not None else None
        raw_size = (
            font_size
            if font_size is not None
            else (tpl.font_size if tpl is not None else None)
        )
        if raw_size is None:
            raise ValueError(
                "font_size must be provided explicitly or by template_name"
            )
        size = validate_font_size(int(raw_size))
        gap = resolve_spacing(spacing, tpl.spacing if tpl is not None else None, size)

        if font is not None:
            cache_name = f"handle:{id(font)}"
            glyph_cache = self._glyph_index_caches.setdefault(cache_name, {})
            key: ShapeKey = (cache_name, text, size, gap)
            shaped = self._shape_cache.get(key)
            if shaped is None:
                shaped = shape_glyphs(font, text, size, gap, glyph_cache)
                self._shape_cache.set(key, shaped)
            return shaped

        target_font_name = (
            font_name
            if font_name is not None
            else (tpl.font_name if tpl is not None else "default")
        )
        name, resolved_font = self._resolve(target_font_name)
        key = (name, text, size, gap)
        shaped = self._shape_cache.get(key)
        if shaped is None:
            glyph_cache = self._glyph_index_caches.setdefault(name, {})
            shaped = shape_glyphs(resolved_font, text, size, gap, glyph_cache)
            self._shape_cache.set(key, shaped)
        return shaped

    def draw(
        self,
        text: str,
        *,
        pos: tuple[float, float],
        color: ColorType,
        font_size: int | None = None,
        origin: tuple[float, float] = (0, 0),
        rotation: float = 0,
        spacing: float | None = None,
    ) -> None:
        """DEBUG ONLY — immediate draw via canvas, fully bypassing the UBR buffer."""
        template = self._current_template()
        size = validate_font_size(
            template.font_size if font_size is None else font_size
        )
        self.one("@Renderer").canvas.draw_text(
            text=text.replace("\r\n", "\n").replace("\r", "\n"),
            pos=pos,
            color=color,
            font_size=size,
            spacing=resolve_spacing(spacing, template.spacing, size),
            font=self._resolve(template.font_name)[1],
            origin=origin,
            rotation=rotation,
        )

    def render(
        self,
        text: str,
        *,
        pos: tuple[float, float],
        color: ColorType,
        pass_name: str,
        font_size: int | None = None,
        z: int = 0,
        layer: int = 0,
        origin: tuple[float, float] = (0, 0),
        rotation: float = 0,
        spacing: float | None = None,
        screen_space: bool = False,
    ) -> None:
        """Shape and queue glyph quads using their borrowed atlas handle."""
        shaped = self.shape(text, font_size, spacing)
        self.one("@Renderer").render_shaped_text(
            shaped,
            pos=pos,
            pass_name=pass_name,
            color=color,
            origin=origin,
            rotation=rotation,
            z=z,
            layer=layer,
            screen_space=screen_space,
        )

    def measure(
        self, text: str, font_size: int | None = None, spacing: float | None = None
    ) -> tuple[int, int]:
        """Measure integer layout dimensions using the shared shaping cache."""
        shaped = self.shape(text, font_size, spacing)
        return int(shaped.total_width), int(shaped.total_height)
