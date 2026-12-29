from __future__ import annotations

import sys
import types
from pathlib import Path
from unittest.mock import MagicMock, patch

EDITOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(EDITOR_ROOT) not in sys.path:
    sys.path.insert(0, str(EDITOR_ROOT))

from scripts.utils.dialog import (  # noqa: E402
    ask_open_json,
    ask_project_folder,
    ask_save_json,
)


def _fake_tk_modules(
    *,
    open_result: str = "",
    dir_result: str = "",
    save_result: str = "",
    raise_on_tk: Exception | None = None,
) -> tuple[types.ModuleType, MagicMock]:
    root = MagicMock()
    tk_mod = types.ModuleType("tkinter")
    if raise_on_tk is not None:
        tk_mod.Tk = MagicMock(side_effect=raise_on_tk)  # type: ignore[attr-defined]
    else:
        tk_mod.Tk = MagicMock(return_value=root)  # type: ignore[attr-defined]

    fd_mod = types.ModuleType("tkinter.filedialog")
    fd_mod.askopenfilename = MagicMock(return_value=open_result)  # type: ignore[attr-defined]
    fd_mod.askdirectory = MagicMock(return_value=dir_result)  # type: ignore[attr-defined]
    fd_mod.asksaveasfilename = MagicMock(return_value=save_result)  # type: ignore[attr-defined]
    tk_mod.filedialog = fd_mod  # type: ignore[attr-defined]
    return tk_mod, root


def test_dialogs_return_none_when_tkinter_missing() -> None:
    with patch.dict(sys.modules, {"tkinter": None, "tkinter.filedialog": None}):
        assert ask_open_json() is None
        assert ask_project_folder() is None
        assert ask_save_json() is None


def test_dialogs_return_selected_paths_and_destroy_root(tmp_path: Path) -> None:
    json_path = str(tmp_path / "map.json")
    tk_mod, root = _fake_tk_modules(
        open_result=json_path,
        dir_result=str(tmp_path),
        save_result=json_path,
    )
    with patch.dict(
        sys.modules, {"tkinter": tk_mod, "tkinter.filedialog": tk_mod.filedialog}
    ):
        assert ask_open_json("Open", tmp_path) == Path(json_path)
        assert ask_project_folder("Folder", tmp_path) == str(tmp_path)
        assert ask_save_json("Save", tmp_path, "out.json") == Path(json_path)

    assert root.withdraw.call_count == 3
    assert root.attributes.call_count == 3
    assert root.destroy.call_count == 3


def test_dialogs_return_none_on_cancel_and_exception() -> None:
    tk_empty, root_empty = _fake_tk_modules()
    with patch.dict(
        sys.modules,
        {"tkinter": tk_empty, "tkinter.filedialog": tk_empty.filedialog},
    ):
        assert ask_open_json() is None
        assert ask_project_folder() is None
        assert ask_save_json() is None
    assert root_empty.destroy.call_count == 3

    tk_err, _ = _fake_tk_modules(raise_on_tk=RuntimeError("no display"))
    with patch.dict(
        sys.modules, {"tkinter": tk_err, "tkinter.filedialog": tk_err.filedialog}
    ):
        assert ask_open_json() is None
        assert ask_project_folder() is None
        assert ask_save_json() is None
