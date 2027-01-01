"""Workspace bootstrap (init) and environment verification (verify) helpers."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import click

from plyunit_cli._workspace import CliError

_PROBE_PATH = Path(__file__).with_name("_verify_probe.py")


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
        str(_PROBE_PATH),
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
    click.echo("  plyunit-cli example --list           # list examples")
    return 0
