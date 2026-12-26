"""Default exclude lists and optional feature metadata for plyunit-build."""

from __future__ import annotations

# Maps plyunit optional extra name -> module patterns excluded when disabled.
OPTIONAL_FEATURES: dict[str, tuple[str, ...]] = {
    "imgui": (
        "plyunit.services.imgui",
        "imgui_bundle",
        "OpenGL",
    ),
    "physics": (
        "plyunit.backends.physics.pymunk",
        "pymunk",
    ),
}

# Optional plyunit-vfs codec/crypto dependencies (excluded automatically unless
# required by cfg.compression / cfg.encryption or explicitly included).
# Note: cffi is intentionally NOT excluded because raylib depends on it.
VFS_OPTIONAL_DEPS: dict[str, tuple[str, ...]] = {
    "zstd": ("zstandard",),
    "aes256gcm": ("cryptography",),
}

# Maps third-party distribution names (normalized lowercase, separators -> "_")
# to the corresponding optional feature name.
DISTRIBUTION_TO_FEATURE: dict[str, str] = {
    "imgui_bundle": "imgui",
    "pyopengl": "imgui",
    "pymunk": "physics",
}

VALID_FEATURES: frozenset[str] = frozenset(OPTIONAL_FEATURES)

# Dev/test/GUI stdlib modules unused by games when exclude_defaults=True.
DEFAULT_NOFOLLOW_IMPORTS: tuple[str, ...] = (
    "pytest",
    "_pytest",
    "unittest",
    "doctest",
    "pydoc",
    "pydoc_data",
    "tkinter",
    "_tkinter",
    "turtle",
    "turtledemo",
    "idlelib",
    "pip",
    "setuptools",
    "wheel",
    "distutils",
    "pkg_resources",
    "ensurepip",
    "venv",
    "lib2to3",
    "test",
    "xmlrpc",
    "rich",
    "pygments",
    "markdown_it",
)

# Nuitka anti-bloat --noinclude-<mode>-mode=nofollow flags when exclude_defaults=True.
# Maps module name -> Nuitka --noinclude-<flag>-mode flag name.
DEFAULT_NOINCLUDE_MODES: dict[str, str] = {
    "pytest": "pytest",
    "unittest": "unittest",
    "setuptools": "setuptools",
    "pydoc": "pydoc",
    "IPython": "IPython",
    "dask": "dask",
    "numba": "numba",
}
