"""Native file and folder picker dialog helpers."""

from __future__ import annotations

import contextlib
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

__all__ = ("ask_open_json", "ask_project_folder", "ask_save_json")


def ask_open_json(
    title: str = "Open JSON",
    initial_dir: Path | None = None,
) -> Path | None:
    """Prompt the user to pick an existing JSON file."""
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
        chosen = filedialog.askopenfilename(
            title=title,
            initialdir=str(initial_dir) if initial_dir is not None else None,
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")],
        )
        return Path(chosen) if chosen else None
    except Exception:
        logger.exception("Open dialog '%s' failed", title)
        return None
    finally:
        if root is not None:
            with contextlib.suppress(Exception):
                root.destroy()


def ask_project_folder(
    title: str = "Open Project",
    initial_dir: Path | None = None,
) -> str | None:
    """Prompt the user to pick an existing project folder."""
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
        chosen = filedialog.askdirectory(
            title=title,
            initialdir=str(initial_dir) if initial_dir is not None else None,
        )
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
    """Prompt the user for a destination JSON file path."""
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
