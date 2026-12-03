"""Meta package for plyunit unified C extension (required at runtime).

Compiled module: ``plyunit._native`` exposing submodules
(``batch``, ``fb``, ``particle``, ``transform``).
"""

from __future__ import annotations

__version__ = "0.3.0"

_SUBMODULES = ("batch", "fb", "particle", "transform")


def _load_ext():
    """Import the compiled unified native extension module, or return ``None``."""
    try:
        ext = __import__("plyunit._native", fromlist=["_native"])
    except Exception:
        return None
    if all(hasattr(ext, name) for name in _SUBMODULES):
        return ext
    return None


def is_extension_available() -> bool:
    """True if the unified native C extension can be imported."""
    return _load_ext() is not None


def extension_version() -> str | None:
    """Return the version reported by the C extension, if available.

    Returns:
        The extension version string, or ``None`` when the extension is
        missing or does not expose a ``version``.
    """
    ext = _load_ext()
    if ext is None:
        return None
    version = getattr(ext, "version", None)
    if callable(version):
        return str(version())
    return None
