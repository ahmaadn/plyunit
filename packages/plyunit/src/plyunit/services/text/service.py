"""Raylib text service — fonts, templates, shaping cache, and vfs:// loading."""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Self, cast

import raylib as rl

from plyunit.core.types import ColorType
from plyunit.core.units.service_unit import ServiceUnit
from plyunit.handler import Font, Image
from plyunit.native import load_buffer
from plyunit.utils.asset_registry import AssetRegistry, DedupKey
from plyunit.utils.io import read_bytes_with_hash, read_json, resolve_asset_uri
from plyunit.utils.text import bstr
from plyunit.utils.vfs_uri import default_asset_id_from_path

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
]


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
        offset, size, uv = quad
        self.offsets.push_2(offset[0], offset[1])  # type: ignore[attr-defined]
        self.sizes.push_2(size[0], size[1])  # type: ignore[attr-defined]
        self.uvs.push_4(uv[0], uv[1], uv[2], uv[3])  # type: ignore[attr-defined]


def _glyph_index(font: rl.Font, ch: str, glyph_index_cache: dict[int, int]) -> int:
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
    """Compute position/size/UV for each visible glyph in ``text``."""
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


def _decode_font_bytes(
    data: bytes,
    suffix: str,
    label: str,
    color_key: ColorType | None,
    first_char: int | None,
) -> rl.Font:
    """Decode font bytes into raylib font memory, releasing CPU images early."""
    if suffix != _PNG_SUFFIX:
        return rl.LoadFontFromMemory(bstr(suffix), data, len(data), 32, rl.ffi.NULL, 0)
    if color_key is None or first_char is None:
        raise ValueError(
            f"bitmap font {label!r} requires explicit color_key and first_char"
        )
    font_image = Image.from_memory(data, suffix)
    try:
        if not rl.IsImageValid(font_image.raw_image):
            raise OSError(f"failed to load bitmap font image {label!r}")
        return rl.LoadFontFromImage(font_image.raw_image, color_key, first_char)
    finally:
        rl.UnloadImage(font_image.raw_image)


class Text(ServiceUnit):
    """Text service (raylib): ``vfs://`` fonts, templates, shaping cache, and draw."""

    def __init__(
        self, tags: set[str] | None = None, config_reader: ConfigReader = read_json
    ) -> None:
        super().__init__("Text", tags={"service", "text"} | (tags or set()))
        self._config_reader = config_reader
        self._registry: AssetRegistry[rl.Font, Font] = AssetRegistry("font")
        self._default_handle: Font | None = None
        self._default_generation = 0
        self._glyph_index_caches: dict[str, dict[int, int]] = {}
        self._templates: AssetRegistry[TemplateText, TemplateText] = AssetRegistry(
            "template"
        )
        self._selected_template_name: str | None = None
        self._shape_cache = ShapeCache()

    def _dispose_raw_font(self, raw: rl.Font) -> None:
        rl.UnloadFont(raw)

    def __getitem__(self, item: str) -> Self:
        self.get_template(item)
        self._selected_template_name = item
        return self

    def load(self, config_uri: str, *, replace: bool = False) -> None:
        """Load fonts and templates from a ``vfs://`` or ``uid://`` JSON config."""
        config = self._config_reader(config_uri)
        if not config:
            logger.error("Failed to load config from '%s'", config_uri)
            return
        fonts = config.get("fonts", {})
        templates = config.get("templates", {})
        if not isinstance(fonts, Mapping) or not isinstance(templates, Mapping):
            raise ValueError("text config fonts and templates must be mappings")
        self._load_fonts(fonts, replace=replace)
        self.load_templates(cast(TemplateConfig, templates), replace=replace)

    def _load_fonts(self, fonts: Mapping[str, object], *, replace: bool) -> None:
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
            self.load_font(
                str(path),
                asset_id=font_name,
                color_key=color_key,
                first_char=first_char,
                replace=replace,
            )

    def load_font(
        self,
        uri: str,
        *,
        asset_id: str | None = None,
        color_key: ColorType | None = None,
        first_char: int | None = None,
        replace: bool = False,
    ) -> Font:
        """Load a font from ``vfs://`` or ``uid://`` with dedup and refcounting."""
        rel_path, _, uid = resolve_asset_uri(uri)
        resolved_id = asset_id or default_asset_id_from_path(rel_path)
        if resolved_id == "default":
            raise ValueError(
                "Font asset_id 'default' is reserved for raylib's built-in font"
            )

        suffix = PurePosixPath(rel_path).suffix.lower() or Path(rel_path).suffix.lower()
        data, content_hash = read_bytes_with_hash(uri)
        dedup_key: DedupKey = (
            f"hash:{content_hash}",
            (
                ("color_key", tuple(color_key) if color_key is not None else None),
                ("first_char", first_char),
            ),
        )

        def _factory() -> rl.Font:
            nonlocal data
            raw = _decode_font_bytes(data, suffix, uri, color_key, first_char)
            default = rl.GetFontDefault()
            if default.texture.id > 0 and raw.texture.id == default.texture.id:
                raise OSError(
                    f"failed to load font {resolved_id!r} from {uri!r}; "
                    "raylib returned the default font"
                )
            if not _font_is_valid(raw):
                rl.UnloadFont(raw)
                raise OSError(f"failed to load font {resolved_id!r} from {uri!r}")
            return raw

        previous = self._registry.get_or_none(resolved_id)
        try:
            handle = self._registry.register(
                resolved_id,
                dedup_key=dedup_key,
                uid=uid,
                primary_path=rel_path,
                factory=_factory,
                make_handle=lambda aid, h_uid, gen, raw: Font.from_raw(
                    raw,
                    texture_id=f"font:{id(self)}:{aid}:{gen}",
                    asset_id=aid,
                    uid=h_uid,
                    generation=gen,
                ),
                dispose=self._dispose_raw_font,
                replace=replace,
            )
        finally:
            del data

        if previous is not None and previous is not handle:
            previous.raw_font = None
            previous._valid = False
        self._glyph_index_caches.pop(resolved_id, None)
        self._shape_cache.clear()
        logger.debug("Loaded font '%s' from '%s'", resolved_id, uri)
        return handle

    def get_font(self, asset_id: str = "default") -> Font:
        """Return a named font handle, failing fast with ``KeyError`` if absent."""
        return self._resolve(asset_id)[1]

    def unload_fonts(self) -> None:
        """Release owned fonts and caches; never passes built-in default to raylib."""
        self._glyph_index_caches.clear()
        self._shape_cache.clear()
        errors: list[Exception] = []
        for aid, font in list(self._registry.aliases.items()):
            try:
                self._registry.unregister(aid, dispose=self._dispose_raw_font)
            except Exception as exc:
                errors.append(exc)
                continue
            font.raw_font = None
            font._valid = False
        if self._default_handle is not None:
            self._default_handle.raw_font = None
            self._default_handle._valid = False
            self._default_handle = None
        if errors:
            raise ExceptionGroup("failed to unload fonts", errors)

    def _has_font(self, asset_id: str) -> bool:
        return asset_id == "default" or self._registry.has(asset_id)

    def _default_font(self) -> Font:
        font = self._default_handle
        if font is None or not font._valid or not _font_is_valid(font.raw_font):
            self._glyph_index_caches.pop("default", None)
            self._shape_cache.clear()
            if font is not None:
                font.raw_font = None
                font._valid = False
                self._default_handle = None
            raw = rl.GetFontDefault()
            if not _font_is_valid(raw):
                raise RuntimeError(
                    "raylib default font is unavailable; initialize the window first"
                )
            self._default_generation += 1
            font = Font.from_raw(
                raw,
                texture_id=f"font:{id(self)}:default:{self._default_generation}",
                asset_id="default",
                generation=self._default_generation,
            )
            self._default_handle = font
        return font

    def _resolve(self, asset_id: str) -> tuple[str, Font]:
        if asset_id == "default":
            return "default", self._default_font()
        if asset_id.startswith("uid://"):
            rel_path, _, uid = resolve_asset_uri(asset_id)
            if uid is not None:
                alias = self._registry.find_alias_by_uid(uid)
                if alias is not None:
                    asset_id = alias
                else:
                    asset_id = default_asset_id_from_path(rel_path)
        font = self._registry.get(asset_id)
        if not font._valid or not _font_is_valid(font.raw_font):
            raise ValueError(f"font {asset_id!r} is invalid")
        return font.asset_id, font

    def on_detach(self, app: App) -> None:
        self.unload_fonts()

    def destroy(self) -> None:
        self.unload_fonts()
        super().destroy()

    def load_templates(
        self, templates: TemplateConfig, *, replace: bool = False
    ) -> None:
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
                replace=replace,
            )

    def set_template(
        self,
        template_name: str,
        font_name: str,
        *,
        size: int,
        spacing: float | None = None,
        replace: bool = False,
    ) -> None:
        validate_font_size(size)
        gap = None if spacing is None else resolve_spacing(spacing, None, size)
        if not self._has_font(font_name):
            logger.warning(
                "Font '%s' is not loaded yet for template '%s'.",
                font_name,
                template_name,
            )
        tpl = TemplateText(font_name=font_name, spacing=gap, font_size=size)
        self._templates.register(
            template_name,
            dedup_key=None,
            uid=None,
            factory=lambda: tpl,
            make_handle=lambda _aid, _uid, _gen, t: t,
            dispose=lambda _t: None,
            replace=replace,
        )
        logger.debug("Set template '%s' with font '%s'", template_name, font_name)

    def get_template(self, template_name: str) -> TemplateText:
        template = self._templates.get_or_none(template_name)
        if template is None:
            raise TextError(f"Template {template_name!r} not found")
        return template

    def _current_template(self) -> TemplateText:
        if self._selected_template_name is None:
            raise TextError("No text template selected; call set_template() first")
        return self.get_template(self._selected_template_name)

    def shape(
        self, text: str, font_size: int | None = None, spacing: float | None = None
    ) -> ShapedText:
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
            cache_name = f"handle:{font.asset_id}:{font.generation}"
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
        cache_key_name = f"{name}:{resolved_font.generation}"
        key = (cache_key_name, text, size, gap)
        shaped = self._shape_cache.get(key)
        if shaped is None:
            glyph_cache = self._glyph_index_caches.setdefault(cache_key_name, {})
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
        shaped = self.shape(text, font_size, spacing)
        return int(shaped.total_width), int(shaped.total_height)
