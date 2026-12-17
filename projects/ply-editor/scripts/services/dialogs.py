from __future__ import annotations

import contextlib
import logging

logger = logging.getLogger(__name__)


__all__ = ("ask_project_folder",)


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
