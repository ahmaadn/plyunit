"""plyunit-build: PAK packer and Nuitka build orchestrator (lazy facade)."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from plyunit_build.codegen import write_entry_wrapper
    from plyunit_build.config import BuildConfig, load_config
    from plyunit_build.exceptions import BuildError, ConfigError
    from plyunit_build.nuitka import build_nuitka_command, run_build
    from plyunit_build.packer import inspect_pak, pack_directory

__all__ = (
    "BuildConfig",
    "BuildError",
    "ConfigError",
    "build_nuitka_command",
    "inspect_pak",
    "load_config",
    "pack_directory",
    "run_build",
    "write_entry_wrapper",
)

_EXPORTS: dict[str, tuple[str, str]] = {
    "BuildConfig": ("plyunit_build.config", "BuildConfig"),
    "BuildError": ("plyunit_build.exceptions", "BuildError"),
    "ConfigError": ("plyunit_build.exceptions", "ConfigError"),
    "build_nuitka_command": ("plyunit_build.nuitka", "build_nuitka_command"),
    "inspect_pak": ("plyunit_build.packer", "inspect_pak"),
    "load_config": ("plyunit_build.config", "load_config"),
    "pack_directory": ("plyunit_build.packer", "pack_directory"),
    "run_build": ("plyunit_build.nuitka", "run_build"),
    "write_entry_wrapper": ("plyunit_build.codegen", "write_entry_wrapper"),
}


def __getattr__(name: str) -> object:
    target = _EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    mod_name, attr_name = target
    mod = __import__(mod_name, fromlist=[attr_name])
    value = getattr(mod, attr_name)
    globals()[name] = value
    return value
