"""Verify the plyunit workspace install (deps + Rust native extension).

Run from the monorepo root::

    uv run python scripts/verify_install.py   # or ./verify.sh

Checks that the Python env, raylib, and compiled unified Rust extension module
(``plyunit._native`` with required submodules ``buffer``, ``batch``, ``fb``,
``particle``, ``transform``) are importable, plus reports the Rust Rapier 2D
physics submodule (``_native.physics``).
"""

from __future__ import annotations

import importlib
import sys

_FIX_HINTS = """Fix (build Rust extension in WSL Debian -> Windows _native.pyd):
  1) One-time in WSL Debian:
       sudo apt update && sudo apt install -y lld clang
  2) Build & install plyunit._native.pyd:
       ./scripts/build_native_wsl.sh           # core only
       ./scripts/build_native_wsl.sh --rapier  # core + Rapier 2D physics
  3) Re-run: ./verify.sh"""


def _ok(label: str, detail: str) -> None:
    print(f"  [ok]   {label:<18} {detail}")


def _skip(label: str, detail: str) -> None:
    print(f"  [skip] {label:<18} {detail}")


def _fail(label: str, detail: str) -> None:
    print(f"  [FAIL] {label:<18} {detail}")


def _ext_version(module: object) -> str:
    version = getattr(module, "version", None)
    return str(version()) if callable(version) else "imported"


def main() -> int:
    failures: list[str] = []

    print("plyunit workspace check")
    _ok("python", f"{sys.version.split()[0]} ({sys.executable})")

    try:
        plyunit = importlib.import_module("plyunit")
        _ok("plyunit", f"{plyunit.__version__} ({plyunit.__file__})")
    except Exception as exc:  # pragma: no cover - env-dependent
        failures.append("plyunit")
        _fail("plyunit", f"import failed: {exc}")
        print(_FIX_HINTS)
        return 1

    try:
        import raylib  # noqa: F401

        _ok("raylib", "loaded")
    except Exception as exc:
        failures.append("raylib")
        _fail("raylib", f"import failed: {exc}")

    try:
        native = importlib.import_module("plyunit._native")
        _ok("_native", _ext_version(native))
    except Exception as exc:
        failures.append("_native")
        _fail("_native", f"import failed: {exc}")
        native = None

    if native is not None:
        for sub in ("buffer", "batch", "fb", "particle", "transform"):
            submod = getattr(native, sub, None)
            if submod is None:
                failures.append(f"_native.{sub}")
                _fail(f"_native.{sub}", "missing submodule")
            else:
                _ok(f"_native.{sub}", _ext_version(submod))

        phys = getattr(native, "physics", None)
        if phys is not None:
            _ok("_native.physics", _ext_version(phys))
        else:
            _skip(
                "_native.physics",
                "optional (rebuild with ./scripts/build_native_wsl.sh --rapier)",
            )

    if failures:
        print(_FIX_HINTS)
        return 1

    print("All checks passed. Try: uv run python examples/cli.py --shapes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
