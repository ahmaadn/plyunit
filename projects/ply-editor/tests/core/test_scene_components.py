from __future__ import annotations

import sys
from pathlib import Path

import pytest

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.models.scene_components import (  # noqa: E402
    Label,
    Sprite,
    Transform2D,
    clone_component,
    decode_component,
    encode_component,
)
from scripts.core.schema import iter_editable  # noqa: E402


def test_scene_components_expose_editable_schema_fields() -> None:
    t_fields = {spec.name: spec for spec in iter_editable(Transform2D)}
    assert {"x", "y", "rotation", "scale_x", "scale_y", "visible"} == set(t_fields)
    assert t_fields["rotation"].meta.kind == "angle"

    s_fields = {spec.name: spec for spec in iter_editable(Sprite)}
    assert {"asset_id", "width", "height", "tint", "layer", "flip_x", "flip_y"} == set(
        s_fields
    )
    assert s_fields["asset_id"].meta.kind == "asset"
    assert s_fields["tint"].meta.kind == "color"

    l_fields = {spec.name: spec for spec in iter_editable(Label)}
    assert {"text", "font_size", "color"} == set(l_fields)
    assert l_fields["color"].meta.kind == "color"


def test_encode_decode_and_clone_roundtrip() -> None:
    transform = Transform2D(
        x=12.5, y=-4.0, rotation=45.0, scale_x=2.0, scale_y=0.5, visible=False
    )
    assert decode_component(encode_component(transform)) == transform

    sprite = Sprite(
        asset_id="hero",
        width=64.0,
        height=48.0,
        tint=(100, 150, 200, 255),
        layer=5,
        flip_x=True,
        flip_y=False,
    )
    assert decode_component(encode_component(sprite)) == sprite

    label = Label(text="Score", font_size=24, color=(255, 220, 0, 255))
    assert decode_component(encode_component(label)) == label

    cloned = clone_component(sprite)
    assert cloned == sprite
    assert cloned is not sprite


def test_decode_handles_invalid_values_and_unknown_type() -> None:
    assert decode_component({"type": "UnknownComponent"}) is None
    decoded = decode_component({
        "type": "Sprite",
        "width": -5,
        "height": "bad",
        "tint": [999, -10, "x", 128],
    })
    assert isinstance(decoded, Sprite)
    assert decoded.width == 1.0
    assert decoded.height == 32.0
    assert decoded.tint == (255, 0, 255, 128)

    tf = decode_component({"type": "Transform2D", "visible": "false"})
    assert isinstance(tf, Transform2D)
    assert tf.visible is False
    sp = decode_component({"type": "Sprite", "flip_x": "true", "flip_y": "0"})
    assert isinstance(sp, Sprite)
    assert sp.flip_x is True
    assert sp.flip_y is False

    with pytest.raises(TypeError):
        encode_component(object())
