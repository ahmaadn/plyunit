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
        KeyBinding.KEY_SPACE,
        MouseButtonBinding.left,
        MouseWheelBinding(1),
        GamepadButtonBinding("a", player=0),
        GamepadAxisBinding("right_trigger", player=0, threshold=0.4),
        TouchBinding(0),
    )
    assert KeyBinding.KEY_SPACE == KeyBinding(32)
    assert isinstance(KeyBinding.KEY_A, KeyBinding)
    assert MouseButtonBinding.left == MouseButtonBinding("left")
    assert isinstance(MouseButtonBinding.right, MouseButtonBinding)
    for btn in ("left", "right", "middle", "side", "extra", "forward", "back"):
        assert getattr(MouseButtonBinding, btn) == MouseButtonBinding(btn)  # type: ignore[arg-type]
    assert len(inp.get_bindings("jump")) == 6
    inp.rebind("jump", KeyBinding.KEY_SPACE, KeyBinding.KEY_W)
    assert KeyBinding.KEY_W in inp.get_bindings("jump")
    assert KeyBinding.KEY_SPACE not in inp.get_bindings("jump")

    ctrl_alt_a = KeyBinding.KEY_A.with_mods(ctrl=True, alt=True)
    assert ctrl_alt_a == KeyBinding(KeyBinding.KEY_A.key, ctrl=True, alt=True)
    # with_mods replaces all modifier flags (omitted default to False).
    assert ctrl_alt_a.with_mods(left_shift=True) == KeyBinding(
        KeyBinding.KEY_A.key, left_shift=True
    )
    inp.bind("combo", ctrl_alt_a, KeyBinding.KEY_S.with_mods(left_ctrl=True))

    payload = inp.to_dict()
    assert payload["actions"]["jump"][0] == {"type": "key", "key": KeyBinding.KEY_W.key}
    assert payload["actions"]["combo"][0] == {
        "type": "key",
        "key": KeyBinding.KEY_A.key,
        "ctrl": True,
        "alt": True,
    }
    assert payload["actions"]["combo"][1] == {
        "type": "key",
        "key": KeyBinding.KEY_S.key,
        "left_ctrl": True,
    }

    inp2 = Input()
    inp2.load_dict(payload)
    assert inp2.get_bindings("jump") == inp.get_bindings("jump")
    assert inp2.get_bindings("combo") == inp.get_bindings("combo")

    with pytest.raises(ValueError):
        inp2.load_dict({"actions": {"broken": [{"type": "nope"}]}})
    with pytest.raises(ValueError, match="must be a bool"):
        inp2.load_dict({"actions": {"broken": [{"type": "key", "key": 65, "ctrl": 1}]}})
    # Atomic failure leaves existing bindings intact.
    assert len(inp2.get_bindings("jump")) == 6
