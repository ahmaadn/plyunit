"""Lightweight editor scene components driven by ``scripts.core.schema``."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated, Any, Final

from scripts.core.schema import Editable

__all__ = (
    "ADDABLE_COMPONENT_NAMES",
    "COMPONENT_TYPES",
    "ColorRGBA",
    "Label",
    "Sprite",
    "Transform2D",
    "clone_component",
    "decode_component",
    "encode_component",
)

ColorRGBA = tuple[int, int, int, int]


def _clamp_byte(value: Any, default: int = 255) -> int:
    try:
        iv = int(value)
    except (TypeError, ValueError):
        return default
    return max(0, min(255, iv))


def _parse_rgba(raw: Any, default: ColorRGBA = (255, 255, 255, 255)) -> ColorRGBA:
    if isinstance(raw, (list, tuple)) and len(raw) == 4:
        return (
            _clamp_byte(raw[0], default[0]),
            _clamp_byte(raw[1], default[1]),
            _clamp_byte(raw[2], default[2]),
            _clamp_byte(raw[3], default[3]),
        )
    return default


def _parse_float(raw: Any, default: float) -> float:
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


def _parse_int(raw: Any, default: int) -> int:
    try:
        return int(raw)
    except (TypeError, ValueError):
        return default


def _parse_bool(raw: Any, default: bool) -> bool:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, (int, float)):
        return bool(raw)
    if isinstance(raw, str):
        lowered = raw.strip().lower()
        if lowered in ("true", "1", "yes"):
            return True
        if lowered in ("false", "0", "no"):
            return False
    return default


@dataclass(slots=True)
class Transform2D:
    """Editable 2D transform mirrored onto ``plyunit.NodeUnit.transform``."""

    x: Annotated[float, Editable(label="X", speed=1.0)] = 0.0
    y: Annotated[float, Editable(label="Y", speed=1.0)] = 0.0
    rotation: Annotated[
        float,
        Editable(label="Rotation", kind="angle", min=-360.0, max=360.0, speed=0.5),
    ] = 0.0
    scale_x: Annotated[
        float, Editable(label="Scale X", min=0.01, max=100.0, speed=0.05)
    ] = 1.0
    scale_y: Annotated[
        float, Editable(label="Scale Y", min=0.01, max=100.0, speed=0.05)
    ] = 1.0
    visible: Annotated[bool, Editable(label="Visible")] = True


@dataclass(slots=True)
class Sprite:
    """Editable sprite appearance referencing an editor asset ID."""

    asset_id: Annotated[str, Editable(label="Asset", kind="asset")] = ""
    width: Annotated[float, Editable(label="Width", min=1.0, max=8192.0, speed=1.0)] = (
        32.0
    )
    height: Annotated[
        float, Editable(label="Height", min=1.0, max=8192.0, speed=1.0)
    ] = 32.0
    tint: Annotated[tuple[int, int, int, int], Editable(label="Tint", kind="color")] = (
        255,
        255,
        255,
        255,
    )
    layer: Annotated[
        int, Editable(label="Layer", min=-1000.0, max=1000.0, speed=1.0)
    ] = 0
    flip_x: Annotated[bool, Editable(label="Flip X")] = False
    flip_y: Annotated[bool, Editable(label="Flip Y")] = False


@dataclass(slots=True)
class Label:
    """Editable world-space text label component."""

    text: Annotated[str, Editable(label="Text")] = "Label"
    font_size: Annotated[
        int, Editable(label="Font Size", min=6.0, max=256.0, speed=1.0)
    ] = 16
    color: Annotated[
        tuple[int, int, int, int], Editable(label="Color", kind="color")
    ] = (
        255,
        255,
        255,
        255,
    )


COMPONENT_TYPES: Final[dict[str, type]] = {
    "Transform2D": Transform2D,
    "Sprite": Sprite,
    "Label": Label,
}

ADDABLE_COMPONENT_NAMES: Final[tuple[str, ...]] = ("Sprite", "Label")


def encode_component(comp: object) -> dict[str, Any]:
    """Serialize a known editor scene component into a JSON-safe dictionary."""
    if isinstance(comp, Transform2D):
        return {
            "type": "Transform2D",
            "x": float(comp.x),
            "y": float(comp.y),
            "rotation": float(comp.rotation),
            "scale_x": float(comp.scale_x),
            "scale_y": float(comp.scale_y),
            "visible": comp.visible,
        }
    if isinstance(comp, Sprite):
        return {
            "type": "Sprite",
            "asset_id": comp.asset_id,
            "width": float(comp.width),
            "height": float(comp.height),
            "tint": list(comp.tint),
            "layer": comp.layer,
            "flip_x": comp.flip_x,
            "flip_y": comp.flip_y,
        }
    if isinstance(comp, Label):
        return {
            "type": "Label",
            "text": comp.text,
            "font_size": comp.font_size,
            "color": list(comp.color),
        }
    raise TypeError(f"Unsupported scene component type: {type(comp).__name__}")


def decode_component(raw: dict[str, Any]) -> object | None:
    """Deserialize a component dictionary back into a component dataclass."""
    comp_type = raw.get("type")
    if comp_type == "Transform2D":
        return Transform2D(
            x=_parse_float(raw.get("x"), 0.0),
            y=_parse_float(raw.get("y"), 0.0),
            rotation=_parse_float(raw.get("rotation"), 0.0),
            scale_x=_parse_float(raw.get("scale_x"), 1.0),
            scale_y=_parse_float(raw.get("scale_y"), 1.0),
            visible=_parse_bool(raw.get("visible"), True),
        )
    if comp_type == "Sprite":
        return Sprite(
            asset_id=str(raw.get("asset_id", "")),
            width=max(1.0, _parse_float(raw.get("width"), 32.0)),
            height=max(1.0, _parse_float(raw.get("height"), 32.0)),
            tint=_parse_rgba(raw.get("tint")),
            layer=_parse_int(raw.get("layer"), 0),
            flip_x=_parse_bool(raw.get("flip_x"), False),
            flip_y=_parse_bool(raw.get("flip_y"), False),
        )
    if comp_type == "Label":
        return Label(
            text=str(raw.get("text", "Label")),
            font_size=max(6, min(256, _parse_int(raw.get("font_size"), 16))),
            color=_parse_rgba(raw.get("color")),
        )
    return None


def clone_component(comp: object) -> object:
    """Return a deep copy of a known editor scene component."""
    decoded = decode_component(encode_component(comp))
    if decoded is None:
        raise TypeError(f"Cannot clone unsupported component: {type(comp).__name__}")
    return decoded
