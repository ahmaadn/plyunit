from __future__ import annotations

import sys
from pathlib import Path

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.core.command import Command, CompositeCommand  # noqa: E402
from scripts.core.history import History, HistoryEvent  # noqa: E402


class _State:
    def __init__(self) -> None:
        self.value: int = 0


class _SetVal(Command):
    def __init__(
        self, state: _State, old: int, new: int, *, label: str = "SetVal"
    ) -> None:
        self.state = state
        self.old = old
        self.new = new
        self.label = label

    def execute(self) -> None:
        self.state.value = self.new

    def undo(self) -> None:
        self.state.value = self.old

    def merge(self, newer: Command) -> bool:
        if not isinstance(newer, _SetVal) or newer.state is not self.state:
            return False
        self.new = newer.new
        return True


def test_history_execute_undo_redo_and_limit() -> None:
    state = _State()
    events_seen: list[HistoryEvent] = []
    history = History(
        listener=lambda _cmd, ev: events_seen.append(ev),
        limit=2,
    )

    assert not history.can_undo
    assert not history.can_redo
    assert history.undo() is None
    assert history.redo() is None

    history.execute(_SetVal(state, 0, 1))
    history.execute(_SetVal(state, 1, 2))
    history.execute(_SetVal(state, 2, 3))
    assert state.value == 3
    assert history.undo_count == 2  # oldest dropped by limit=2

    history.undo()
    assert state.value == 2
    assert history.can_redo
    history.redo()
    assert state.value == 3

    history.undo()
    history.execute(_SetVal(state, 2, 99))
    assert not history.can_redo
    assert events_seen[-1] == "execute"


def test_history_gesture_coalescing_collapses_drag() -> None:
    state = _State()
    history = History()

    history.begin_gesture()
    assert history.in_gesture
    history.execute(_SetVal(state, 0, 1))
    history.execute(_SetVal(state, 1, 5))
    history.execute(_SetVal(state, 5, 10))
    history.end_gesture()
    assert not history.in_gesture

    assert state.value == 10
    assert history.undo_count == 1

    history.undo()
    assert state.value == 0
    history.redo()
    assert state.value == 10


def test_composite_command_runs_forward_and_undoes_in_reverse() -> None:
    log: list[str] = []

    class _Step(Command):
        def __init__(self, name: str) -> None:
            self.name = name

        def execute(self) -> None:
            log.append(f"+{self.name}")

        def undo(self) -> None:
            log.append(f"-{self.name}")

    comp = CompositeCommand("batch", [_Step("a"), _Step("b"), _Step("c")])
    comp.execute()
    assert log == ["+a", "+b", "+c"]
    comp.undo()
    assert log == ["+a", "+b", "+c", "-c", "-b", "-a"]
