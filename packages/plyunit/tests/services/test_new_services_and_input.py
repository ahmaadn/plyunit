from __future__ import annotations

from pathlib import Path

import pytest

from plyunit.services.input import (
    GamepadAxisBinding,
    GamepadButtonBinding,
    Input,
    KeyBinding,
    MouseButtonBinding,
    MouseWheelBinding,
    TouchBinding,
)
from plyunit.services.render_pipeline import (
    PipelineStage,
    RenderPipeline,
    RenderPipelineError,
)
from plyunit.services.user_storage import PathTraversalError, UserStorage


def test_user_storage_areas_atomic_io_and_traversal(tmp_path: Path) -> None:
    store = UserStorage(app_name="demo_app", org_name="acme", base_dir=tmp_path)
    assert store.root("data") == tmp_path.resolve() / "data"
    assert store.root("config") == tmp_path.resolve() / "config"
    assert store.root("cache") == tmp_path.resolve() / "cache"

    store.write_json("prefs/settings.json", {"volume": 0.75}, area="config")
    assert store.is_file("prefs/settings.json", area="config")
    assert store.read_json("prefs/settings.json", area="config") == {"volume": 0.75}
    assert store.list_dir("prefs", area="config") == ["settings.json"]
    assert store.delete("prefs/settings.json", area="config") is True
    assert store.delete("prefs/settings.json", area="config") is False

    with pytest.raises(PathTraversalError):
        store.resolve("../escape.txt")
    with pytest.raises(PathTraversalError):
        store.resolve("/abs/path.txt")
    with pytest.raises(ValueError):
        UserStorage(app_name="bad/name")


def test_render_pipeline_stage_validation_and_shutdown() -> None:
    pipe = RenderPipeline(size=(320, 180))
    stage = PipelineStage(name="custom", custom_draw=lambda src, sz: None)
    pipe.add_stage(stage)
    assert pipe.get_stage("custom") is stage

    with pytest.raises(RenderPipelineError):
        pipe.add_stage(PipelineStage(name="custom", custom_draw=lambda src, sz: None))
    with pytest.raises(RenderPipelineError):
        pipe.add_stage(PipelineStage(name="empty"))

    pipe.set_stage_enabled("custom", False)
    assert pipe.get_stage("custom").enabled is False  # type: ignore[union-attr]
    assert pipe.remove_stage("custom") is True
    pipe.shutdown()
    with pytest.raises(RuntimeError):
        pipe.execute(None)  # type: ignore[arg-type]


def test_unified_input_bind_rebind_and_serialization() -> None:
    inp = Input()
    inp.bind(
        "jump",
        KeyBinding(32),
        MouseButtonBinding("left"),
        MouseWheelBinding(1),
        GamepadButtonBinding("a", player=0),
        GamepadAxisBinding("right_trigger", player=0, threshold=0.4),
        TouchBinding(0),
    )
    assert len(inp.get_bindings("jump")) == 6
    inp.rebind("jump", KeyBinding(32), KeyBinding(87))
    assert KeyBinding(87) in inp.get_bindings("jump")
    assert KeyBinding(32) not in inp.get_bindings("jump")

    payload = inp.to_dict()
    inp2 = Input()
    inp2.load_dict(payload)
    assert inp2.get_bindings("jump") == inp.get_bindings("jump")

    with pytest.raises(ValueError):
        inp2.load_dict({"actions": {"broken": [{"type": "nope"}]}})
    # Atomic failure leaves existing bindings intact.
    assert len(inp2.get_bindings("jump")) == 6
