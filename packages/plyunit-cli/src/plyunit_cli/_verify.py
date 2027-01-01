"""Workspace bootstrap (init) and environment verification (verify) helpers."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import click

from plyunit_cli._workspace import CliError

_VERIFY_SCRIPT = r"""
import importlib
import sys

FIX_HINTS = '''Fix (build Rust extension in WSL Debian -> Windows _native.pyd):
  1) One-time in WSL Debian:
       sudo apt update && sudo apt install -y lld clang
  2) Build & install plyunit._native.pyd:
       ./scripts/build_native_wsl.sh           # core only
       ./scripts/build_native_wsl.sh --rapier  # core + Rapier 2D physics
  3) Re-run: plyunit-cli verify'''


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
    except Exception as exc:
        failures.append("plyunit")
        _fail("plyunit", f"import failed: {exc}")
        print(FIX_HINTS)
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
        print(FIX_HINTS)
        return 1

    print("All checks passed. Try: uv run python examples/cli.py --shapes")
    return 0


raise SystemExit(main())
"""


def run_verify(repo_root: Path) -> int:
    """Verify the plyunit root workspace environment."""
    if not (repo_root / ".venv").is_dir():
        raise CliError(
            f"Root virtual environment not found at {repo_root / '.venv'}. "
            "Run 'plyunit-cli init' first."
        )
    cmd = [
        "uv",
        "run",
        "--no-sync",
        "--project",
        str(repo_root),
        "python",
        "-c",
        _VERIFY_SCRIPT,
    ]
    try:
        result = subprocess.run(cmd, cwd=repo_root, check=False)
    except OSError as exc:
        raise CliError(f"Failed to execute {cmd[0]!r}: {exc}") from exc
    return result.returncode


def _configure_git_hooks(repo_root: Path) -> None:
    if shutil.which("git") is None:
        return
    check = subprocess.run(
        ["git", "rev-parse", "--git-dir"],
        cwd=repo_root,
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    if check.returncode == 0:
        subprocess.run(
            ["git", "config", "core.hooksPath", ".githooks"],
            cwd=repo_root,
            check=False,
        )


def run_init(repo_root: Path, example_args: tuple[str, ...] = ()) -> int:
    """Bootstrap the plyunit workspace (git hooks, uv sync, verify)."""
    click.echo("==> Configuring git hooks (.githooks)")
    _configure_git_hooks(repo_root)

    click.echo("==> Syncing workspace (uv sync)")
    try:
        sync_res = subprocess.run(
            ["uv", "sync", "--directory", str(repo_root)],
            check=False,
        )
    except OSError as exc:
        raise CliError(f"Failed to execute 'uv': {exc}") from exc
    if sync_res.returncode != 0:
        raise CliError(f"uv sync failed (exit {sync_res.returncode})")

    click.echo("==> Verifying install")
    verify_rc = run_verify(repo_root)
    if verify_rc != 0:
        return verify_rc

    if example_args:
        click.echo(f"==> Running example: {' '.join(example_args)}")
        cmd = [
            "uv",
            "run",
            "--no-sync",
            "--project",
            str(repo_root),
            "python",
            "examples/cli.py",
            *example_args,
        ]
        try:
            ex_res = subprocess.run(cmd, cwd=repo_root, check=False)
        except OSError as exc:
            raise CliError(f"Failed to execute {cmd[0]!r}: {exc}") from exc
        return ex_res.returncode

    click.echo("")
    click.echo("Workspace ready. Next steps:")
    click.echo("  plyunit-cli verify                   # re-check install")
    click.echo("  plyunit-cli new my_project           # scaffold a standalone project")
    click.echo("  plyunit-cli list                     # list projects")
    click.echo("  uv run python examples/cli.py --list # list examples")
    return 0
