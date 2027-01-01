"""Environment verification probe executed inside the workspace .venv."""

from __future__ import annotations

import importlib
import platform
import sys


def _build_config(platform_name: str) -> tuple[str | None, str]:
    if platform_name == "win32":
        script = "./scripts/build_native_wsl.sh"
        hints = (
            "Fix (build Rust extension in WSL Debian -> Windows _native.pyd):\n"
            "  1) One-time in WSL Debian:\n"
            "       sudo apt update && sudo apt install -y lld clang\n"
            "  2) Build & install plyunit._native.pyd "
            "(includes rapier & imgui by default):\n"
            f"       {script}           # rapier + imgui (default)\n"
            f"       {script} --rapier  # rapier only\n"
            f"       {script} --imgui   # imgui only\n"
            "  3) Re-run: plyunit-cli verify"
        )
        return script, hints

    if platform_name.startswith("linux"):
        script = "./scripts/build_native_linux.sh"
        hints = (
            "Fix (build native Linux Rust extension -> _native.abi3.so):\n"
            "  1) Build & install plyunit._native.abi3.so "
            "(includes rapier & imgui by default):\n"
            f"       {script}           # rapier + imgui (default)\n"
            f"       {script} --rapier  # rapier only\n"
            f"       {script} --imgui   # imgui only\n"
            "  2) Re-run: plyunit-cli verify"
        )
        return script, hints

    hints = (
        f"Fix (unsupported platform {platform_name!r} for prebuilt helper scripts): "
        "build packages/plyunit-native manually with cargo/maturin, "
        "then re-run: plyunit-cli verify"
    )
    return None, hints


def _ok(label: str, detail: str) -> None:
    print(f"  [ok]   {label:<18} {detail}")


def _skip(label: str, detail: str) -> None:
    print(f"  [skip] {label:<18} {detail}")


def _fail(label: str, detail: str) -> None:
    print(f"  [FAIL] {label:<18} {detail}")


def _ext_version(module: object) -> str:
    version = getattr(module, "version", None)
    return str(version()) if callable(version) else "imported"


def _optional_hint(build_script: str | None, flag: str) -> str:
    if build_script is None:
        return "optional (feature not built)"
    return f"optional (rebuild with {build_script} {flag})"


def main() -> int:
    failures: list[str] = []
    build_script, fix_hints = _build_config(sys.platform)

    print("plyunit workspace check")
    _ok("platform", f"{sys.platform} ({platform.machine()})")
    _ok("python", f"{sys.version.split()[0]} ({sys.executable})")

    try:
        plyunit = importlib.import_module("plyunit")
        _ok("plyunit", f"{plyunit.__version__} ({plyunit.__file__})")
    except Exception as exc:
        _fail("plyunit", f"import failed: {exc}")
        print(fix_hints)
        return 1

    try:
        importlib.import_module("raylib")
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

        for opt, flag in (("physics", "--rapier"), ("imgui", "--imgui")):
            submod = getattr(native, opt, None)
            if submod is not None:
                _ok(f"_native.{opt}", _ext_version(submod))
            else:
                _skip(f"_native.{opt}", _optional_hint(build_script, flag))

    if failures:
        print(fix_hints)
        return 1

    print("All checks passed. Try: plyunit-cli example --shapes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
