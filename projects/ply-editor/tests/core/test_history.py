from __future__ import annotations

import sys
from pathlib import Path

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.command import Command, CompositeCommand  # noqa: E402
from scripts.core.engine_port import NodePort, SceneAccess  # noqa: E402
from scripts.core.history import History, HistoryEvent  # noqa: E402
from scripts.core.node_ref import NodeUid  # noqa: E402


class _FakeScene(SceneAccess):
    def __init__(self) -> None:
        self.value: int = 0

    def find(self, uid: NodeUid) -> NodePort | None:
        _ = uid
        return None

    def create(
        self, kind: str, parent: NodeUid | None, index: int | None = None
    ) -> NodeUid:
        _ = (kind, parent, index)
        return NodeUid(1)

    def remove(self, uid: NodeUid) -> None:
        _ = uid

    def reparent(
        self, uid: NodeUid, parent: NodeUid | None, index: int | None = None
    ) -> None:
        _ = (uid, parent, index)


class _SetVal(Command):
    def __init__(self, old: int, new: int, *, label: str = "SetVal") -> None:
        self.old = old
        self.new = new
        self.label = label

    def execute(self, scene: SceneAccess) -> None:
        assert isinstance(scene, _FakeScene)
        scene.value = self.new

    def undo(self, scene: SceneAccess) -> None:
        assert isinstance(scene, _FakeScene)
        scene.value = self.old

    def merge(self, newer: Command) -> bool:
        if not isinstance(newer, _SetVal):
            return False
        self.new = newer.new
        return True


def test_history_execute_undo_redo_and_limit() -> None:
    scene = _FakeScene()
    events_seen: list[HistoryEvent] = []
    history = History(
        scene,
        listener=lambda _cmd, ev: events_seen.append(ev),
        limit=2,
    )

    assert not history.can_undo
    assert not history.can_redo
    assert history.undo() is None
    assert history.redo() is None

    history.execute(_SetVal(0, 1))
    history.execute(_SetVal(1, 2))
    history.execute(_SetVal(2, 3))
    assert scene.value == 3
    assert history.undo_count == 2  # oldest dropped by limit=2

    history.undo()
    assert scene.value == 2
    assert history.can_redo
    history.redo()
    assert scene.value == 3

    # New command clears redo stack
    history.undo()
    history.execute(_SetVal(2, 99))
    assert not history.can_redo
    assert events_seen[-1] == "execute"


def test_history_gesture_coalescing_collapses_drag() -> None:
    scene = _FakeScene()
    history = History(scene)

    history.begin_gesture()
    assert history.in_gesture
    history.execute(_SetVal(0, 1))
    history.execute(_SetVal(1, 5))
    history.execute(_SetVal(5, 10))
    history.end_gesture()
    assert not history.in_gesture

    assert scene.value == 10
    assert history.undo_count == 1

    history.undo()
    assert scene.value == 0
    history.redo()
    assert scene.value == 10


def test_composite_command_runs_forward_and_undoes_in_reverse() -> None:
    scene = _FakeScene()
    log: list[str] = []

    class _Step(Command):
        def __init__(self, name: str) -> None:
            self.name = name

        def execute(self, scene: SceneAccess) -> None:
            _ = scene
            log.append(f"+{self.name}")

        def undo(self, scene: SceneAccess) -> None:
            _ = scene
            log.append(f"-{self.name}")

    comp = CompositeCommand("batch", [_Step("a"), _Step("b"), _Step("c")])
    comp.execute(scene)
    assert log == ["+a", "+b", "+c"]
    comp.undo(scene)
    assert log == ["+a", "+b", "+c", "-c", "-b", "-a"]
