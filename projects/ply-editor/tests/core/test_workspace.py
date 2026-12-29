"""Flow-oriented tests for WorkspaceState tab management."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from scripts.core.models.document import Document, DocumentKind
from scripts.core.models.workspace import WorkspaceState


@dataclass(slots=True, kw_only=True)
class DummyDocument(Document):
    doc_path: Path | None = None
    doc_title: str = "Untitled"

    @property
    def path(self) -> Path | None:
        return self.doc_path

    @property
    def title(self) -> str:
        return self.doc_title

    def save(self, path: Path | None = None) -> Path:
        target = path or self.doc_path or Path("untitled.json")
        self.clear_dirty()
        return target


def _doc(
    tmp_path: Path,
    rel: str | None,
    *,
    kind: DocumentKind = DocumentKind.MAP,
    title: str | None = None,
    dirty: bool = False,
) -> DummyDocument:
    p = (tmp_path / rel).resolve() if rel is not None else None
    doc = DummyDocument(
        kind=kind,
        doc_path=p,
        doc_title=title or (p.name if p else "Untitled"),
    )
    if dirty:
        doc.mark_dirty()
    return doc


def test_workspace_add_activate_and_queries(tmp_path: Path) -> None:
    ws = WorkspaceState()
    assert ws.is_empty is True
    assert ws.active is None
    assert ws.dirty_tabs == []
    assert ws.activate(0) is False
    assert ws.activate_path(tmp_path / "missing.json") is False
    assert ws.next_tab() is False
    assert ws.previous_tab() is False

    a = _doc(tmp_path, "a/map.json", kind=DocumentKind.MAP, dirty=True)
    b = _doc(tmp_path, "b/map.json", kind=DocumentKind.IMAGE)
    c = _doc(tmp_path, None, kind=DocumentKind.ANIMATION, title="anim")

    ws.add(a)
    assert ws.active is a
    assert ws.is_empty is False
    # activate=False keeps existing active tab when one is already selected
    ws.add(b, activate=False)
    assert ws.active is a
    ws.add(c)
    assert ws.active is c

    assert ws.dirty_tabs == [a]
    assert ws.index_of_path(a.doc_path) == 0  # type: ignore[arg-type]
    assert ws.index_of_path(tmp_path / "nope.json") == -1
    assert ws.activate_path(b.doc_path) is True  # type: ignore[arg-type]
    assert ws.active is b

    assert ws.index_of_kind(DocumentKind.MAP) == [0]
    assert ws.index_of_kind(DocumentKind.IMAGE) == [1]
    assert ws.open_paths() == [str(a.doc_path), str(b.doc_path)]
    assert ws.open_paths(DocumentKind.IMAGE) == [str(b.doc_path)]

    # Duplicate tab titles get parent folder suffix
    suffixes = ws.unique_suffixes()
    assert suffixes == {0: "a", 1: "b", 2: ""}


def test_workspace_next_previous_move_and_external_select(tmp_path: Path) -> None:
    ws = WorkspaceState()
    a = _doc(tmp_path, "a.json")
    b = _doc(tmp_path, "b.json")
    c = _doc(tmp_path, "c.json")
    ws.add(a)
    ws.add(b)
    ws.add(c)
    assert ws.active_index == 2

    assert ws.next_tab() is True
    assert ws.active_index == 0
    assert ws.previous_tab() is True
    assert ws.active_index == 2

    # Move invalid/noop
    assert ws.move(-1, 0) is False
    assert ws.move(0, 9) is False
    assert ws.move(1, 1) is False

    # Move active tab
    assert ws.move(2, 0) is True
    assert [t.title for t in ws.tabs] == ["c.json", "a.json", "b.json"]
    assert ws.active_index == 0

    # Move tab from after active to before active
    ws.activate(1)
    assert ws.move(2, 0) is True
    assert ws.active_index == 2

    # Move tab from before active to after active
    ws.activate(1)
    assert ws.move(0, 2) is True
    assert ws.active_index == 0

    # External tab selection handshake
    assert ws.consume_forced_tab() is None
    ws.select_tab_externally(2)
    assert ws.consume_forced_tab() == 2
    assert ws.consume_forced_tab() is None


def test_workspace_close_variants(tmp_path: Path) -> None:
    ws = WorkspaceState()
    assert ws.close(0) is None
    assert ws.close_others(0) == []

    a = _doc(tmp_path, "a.json")
    b = _doc(tmp_path, "b.json")
    c = _doc(tmp_path, "c.json")
    ws.add(a)
    ws.add(b)
    ws.add(c)
    ws.activate(2)

    # Closing before active shifts active_index left
    assert ws.close(0) is a
    assert ws.active_index == 1
    assert ws.active is c

    # Closing active clamps to last tab
    assert ws.close(1) is c
    assert ws.active_index == 0
    assert ws.active is b

    # Closing last tab resets active_index to -1
    assert ws.close(0) is b
    assert ws.active_index == -1
    assert ws.is_empty is True

    # close_others & close_all
    ws.add(a)
    ws.add(b)
    ws.add(c)
    closed = ws.close_others(1)
    assert closed == [a, c]
    assert ws.tabs == [b]
    assert ws.active_index == 0

    all_closed = ws.close_all()
    assert all_closed == [b]
    assert ws.tabs == []
    assert ws.active_index == -1
