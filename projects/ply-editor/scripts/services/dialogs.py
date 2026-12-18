from __future__ import annotations

import contextlib
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


__all__ = ("ask_project_folder", "ask_save_json")


def ask_project_folder(title: str = "Open Project") -> str | None:
    """Ask the user for an existing project folder.

    Args:
        title: Dialog window title.

    Returns:
        The chosen path, or ``None`` when cancelled/unavailable.
    """
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError:
        logger.warning("tkinter is unavailable; cannot show '%s' dialog", title)
        return None

    root = None
    try:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        chosen = filedialog.askdirectory(title=title)
        return chosen or None
    except Exception:
        logger.exception("File dialog '%s' failed", title)
        return None
    finally:
        if root is not None:
            with contextlib.suppress(Exception):
                root.destroy()


def ask_save_json(
    title: str = "Save JSON",
    initial_dir: Path | None = None,
    default_name: str = "animations.json",
) -> Path | None:
    """Ask the user for a destination JSON file path.

    Args:
        title: Dialog window title.
        initial_dir: Starting directory for the save dialog.
        default_name: Default file name shown in the dialog.

    Returns:
        The chosen ``Path``, or ``None`` when cancelled/unavailable.
    """
    try:
        import tkinter as tk
        from tkinter import filedialog
    except ImportError:
        logger.warning("tkinter is unavailable; cannot show '%s' dialog", title)
        return None

    root = None
    try:
        root = tk.Tk()
        root.withdraw()
        root.attributes("-topmost", True)
        chosen = filedialog.asksaveasfilename(
            title=title,
            initialdir=str(initial_dir) if initial_dir is not None else None,
            initialfile=default_name,
            defaultextension=".json",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        return Path(chosen) if chosen else None
    except Exception:
        logger.exception("Save dialog '%s' failed", title)
        return None
    finally:
        if root is not None:
            with contextlib.suppress(Exception):
                root.destroy()
