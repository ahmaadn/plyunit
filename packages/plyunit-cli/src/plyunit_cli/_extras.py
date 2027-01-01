"""Lazy integration for optional monorepo examples/ and benchmarks/."""

from __future__ import annotations

import subprocess
from pathlib import Path

import click

from plyunit_cli._workspace import CliError


def examples_cli_path(repo_root: Path) -> Path:
    return repo_root / "examples" / "cli.py"


def benchmarks_dir_path(repo_root: Path) -> Path:
    return repo_root / "benchmarks"


def has_examples(repo_root: Path) -> bool:
    """Return True when the optional examples launcher exists in repo_root."""
    return examples_cli_path(repo_root).is_file()


def has_benchmarks(repo_root: Path) -> bool:
    """Return True when the optional benchmarks directory exists in repo_root."""
    return benchmarks_dir_path(repo_root).is_dir()


def normalize_benchmark_name(name: str) -> str:
    """Normalize a benchmark CLI name (e.g. 'bunny_benchmark' -> 'bunny')."""
    return name.strip().lower().replace("_", "-").removesuffix("-benchmark")


def discover_benchmarks(repo_root: Path) -> dict[str, str]:
    """Dynamically discover runnable benchmarks as {cli_name: module_path}."""
    bench_dir = benchmarks_dir_path(repo_root)
    if not bench_dir.is_dir():
        return {}

    found: dict[str, str] = {}
    for entry in sorted(bench_dir.iterdir()):
        if entry.is_file() and entry.name.endswith("_benchmark.py"):
            key = normalize_benchmark_name(entry.stem)
            found[key] = f"benchmarks.{entry.stem}"
        elif entry.is_dir() and (entry / "main.py").is_file():
            key = normalize_benchmark_name(entry.name)
            found[key] = f"benchmarks.{entry.name}.main"
    return found


def _require_root_venv(repo_root: Path) -> None:
    if not (repo_root / ".venv").is_dir():
        raise CliError(
            f"Root virtual environment not found at {repo_root / '.venv'}. "
            "Run 'plyunit-cli init' first."
        )


def _exec_in_root(repo_root: Path, python_args: list[str]) -> int:
    _require_root_venv(repo_root)
    cmd = [
        "uv",
        "run",
        "--no-sync",
        "--project",
        str(repo_root),
        "python",
        *python_args,
    ]
    try:
        result = subprocess.run(cmd, cwd=repo_root, check=False)
    except OSError as exc:
        raise CliError(f"Failed to execute {cmd[0]!r}: {exc}") from exc
    return result.returncode


def run_example(repo_root: Path, args: tuple[str, ...]) -> int:
    """Run examples/cli.py inside the root workspace environment."""
    cli_path = examples_cli_path(repo_root)
    if not cli_path.is_file():
        raise CliError(
            f"Examples are not available in this installation (expected {cli_path})."
        )
    forwarded = list(args) if args else ["--list"]
    return _exec_in_root(repo_root, [str(cli_path), *forwarded])


def run_benchmark(
    repo_root: Path,
    name: str | None,
    args: tuple[str, ...],
) -> int:
    """List or run a benchmark module inside the root workspace environment."""
    bench_dir = benchmarks_dir_path(repo_root)
    if not bench_dir.is_dir():
        raise CliError(
            f"Benchmarks are not available in this installation (expected {bench_dir})."
        )

    benchmarks = discover_benchmarks(repo_root)
    if not name or name == "--list":
        if not benchmarks:
            click.echo(f"No runnable benchmarks found in {bench_dir}")
            return 0
        name_w = max(len("NAME"), *(len(k) for k in benchmarks))
        click.echo(f"{'NAME':<{name_w}}  MODULE")
        for key, module in sorted(benchmarks.items()):
            click.echo(f"{key:<{name_w}}  {module}")
        return 0

    key = normalize_benchmark_name(name)
    module = benchmarks.get(key)
    if module is None:
        known = ", ".join(sorted(benchmarks)) or "(none)"
        raise CliError(f"Unknown benchmark {name!r}. Available: {known}")

    return _exec_in_root(repo_root, ["-m", module, *args])
