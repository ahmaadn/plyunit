"""Click CLI entry point for plyunit-cli."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import click

from plyunit_cli._extras import (
    has_benchmarks,
    has_examples,
    run_benchmark,
    run_example,
)
from plyunit_cli._scaffold import parse_includes, scaffold_project
from plyunit_cli._verify import run_init, run_verify
from plyunit_cli._workspace import (
    CliError,
    ProjectInfo,
    find_repo_root,
    list_projects,
    resolve_project,
    venv_executable,
)

_OPTIONAL_COMMANDS = frozenset({"example", "benchmark"})


class _PlyunitGroup(click.Group):
    """Click group that shows optional example/benchmark commands only if present."""

    def list_commands(self, ctx: click.Context) -> list[str]:
        names = [n for n in super().list_commands(ctx) if n not in _OPTIONAL_COMMANDS]
        try:
            repo_root = find_repo_root()
        except CliError:
            return sorted(names)
        if has_examples(repo_root):
            names.append("example")
        if has_benchmarks(repo_root):
            names.append("benchmark")
        return sorted(names)


def _run_subprocess(cmd: list[str], *, cwd: Path | None = None) -> int:
    try:
        result = subprocess.run(cmd, cwd=cwd, check=False)
    except OSError as exc:
        raise CliError(f"Failed to execute {cmd[0]!r}: {exc}") from exc
    return result.returncode


def _sync_project(project: ProjectInfo) -> None:
    target_dir = project.repo_root if project.mode == "workspace" else project.path
    click.echo(f"==> Syncing {project.name} ({target_dir})")
    rc = _run_subprocess(["uv", "sync", "--directory", str(target_dir)])
    if rc != 0:
        raise CliError(f"uv sync failed (exit {rc})")


@click.group(
    cls=_PlyunitGroup,
    help="Manage, bootstrap, scaffold, and run plyunit projects.",
)
def main() -> None:
    pass


@main.command(
    "example",
    context_settings={"ignore_unknown_options": True},
    help="Run monorepo examples (lazy; only available when examples/ exists).",
)
@click.argument("extra_args", nargs=-1, type=click.UNPROCESSED)
def cmd_example(extra_args: tuple[str, ...]) -> None:
    if extra_args and extra_args[0] == "--":
        extra_args = extra_args[1:]
    try:
        repo_root = find_repo_root()
        rc = run_example(repo_root, extra_args)
    except CliError as exc:
        raise click.ClickException(str(exc)) from exc
    if rc != 0:
        sys.exit(rc)


@main.command(
    "benchmark",
    context_settings={"ignore_unknown_options": True},
    help="List or run benchmarks (lazy; only available when benchmarks/ exists).",
)
@click.argument("name", required=False, default=None)
@click.argument("extra_args", nargs=-1, type=click.UNPROCESSED)
def cmd_benchmark(name: str | None, extra_args: tuple[str, ...]) -> None:
    if extra_args and extra_args[0] == "--":
        extra_args = extra_args[1:]
    try:
        repo_root = find_repo_root()
        rc = run_benchmark(repo_root, name, extra_args)
    except CliError as exc:
        raise click.ClickException(str(exc)) from exc
    if rc != 0:
        sys.exit(rc)


@main.command(
    "init",
    context_settings={"ignore_unknown_options": True},
    help="Bootstrap the workspace (git hooks, uv sync, verify).",
)
@click.argument("example_args", nargs=-1, type=click.UNPROCESSED)
def cmd_init(example_args: tuple[str, ...]) -> None:
    if example_args and example_args[0] == "--":
        example_args = example_args[1:]
    try:
        repo_root = find_repo_root()
        rc = run_init(repo_root, example_args)
    except CliError as exc:
        raise click.ClickException(str(exc)) from exc
    if rc != 0:
        sys.exit(rc)


@main.command("verify", help="Verify workspace deps and Rust native extension.")
def cmd_verify() -> None:
    try:
        repo_root = find_repo_root()
        rc = run_verify(repo_root)
    except CliError as exc:
        raise click.ClickException(str(exc)) from exc
    if rc != 0:
        sys.exit(rc)


@main.command("new", help="Scaffold a new standalone project under projects/<name>.")
@click.argument("name")
@click.option(
    "--isolated",
    is_flag=True,
    help="Embed a standalone copy of plyunit under scripts/plyunit/.",
)
@click.option(
    "--include",
    "include_raw",
    default="",
    help="Comma-separated optional packages (vfs, build).",
)
@click.option(
    "--no-sync",
    is_flag=True,
    help="Skip running 'uv sync' after scaffolding.",
)
def cmd_new(name: str, isolated: bool, include_raw: str, no_sync: bool) -> None:
    try:
        repo_root = find_repo_root()
        include_vfs, include_build = parse_includes(include_raw)
        project_dir, warnings = scaffold_project(
            name,
            repo_root,
            isolated=isolated,
            include_vfs=include_vfs,
            include_build=include_build,
            sync=not no_sync,
        )
    except CliError as exc:
        raise click.ClickException(str(exc)) from exc

    for warning in warnings:
        click.echo(f"WARNING: {warning}", err=True)

    suffix = " (isolated)" if isolated else " (standalone)"
    click.echo(f"Created {project_dir}{suffix}")
    click.echo("")
    click.echo("Run it from anywhere:")
    click.echo(f"  plyunit-cli run {name}")
    click.echo("Or from inside the project folder:")
    click.echo(f"  cd {project_dir} && plyunit-cli run")


@main.command(
    "run",
    context_settings={"ignore_unknown_options": True},
    help="Run a project's entry script from plyunit-build.json.",
)
@click.argument("target", required=False, default=None)
@click.argument("extra_args", nargs=-1, type=click.UNPROCESSED)
def cmd_run(target: str | None, extra_args: tuple[str, ...]) -> None:
    try:
        if target is not None and target.startswith("-"):
            extra_args = (target, *extra_args)
            target = None
        if extra_args and extra_args[0] == "--":
            extra_args = extra_args[1:]
        repo_root = find_repo_root()
        project = resolve_project(target, repo_root)
        if not project.has_venv:
            _sync_project(project)

        if project.mode == "workspace":
            cmd = [
                "uv",
                "run",
                "--no-sync",
                "--project",
                str(project.repo_root),
                "python",
                project.entry,
                *extra_args,
            ]
            rc = _run_subprocess(cmd, cwd=project.path)
        else:
            cmd = [
                "uv",
                "run",
                "--no-sync",
                "--directory",
                str(project.path),
                "python",
                project.entry,
                *extra_args,
            ]
            rc = _run_subprocess(cmd)
    except CliError as exc:
        raise click.ClickException(str(exc)) from exc
    if rc != 0:
        sys.exit(rc)


@main.command("sync", help="Sync a project's virtual environment.")
@click.argument("target", required=False, default=None)
def cmd_sync(target: str | None) -> None:
    try:
        repo_root = find_repo_root()
        project = resolve_project(target, repo_root)
        _sync_project(project)
    except CliError as exc:
        raise click.ClickException(str(exc)) from exc


@main.command("list", help="List projects with plyunit-build.json under projects/.")
def cmd_list() -> None:
    try:
        repo_root = find_repo_root()
        projects = list_projects(repo_root)
    except CliError as exc:
        raise click.ClickException(str(exc)) from exc

    if not projects:
        click.echo(
            f"No projects with plyunit-build.json found in {repo_root / 'projects'}"
        )
        return

    name_w = max(len("NAME"), *(len(p.name) for p in projects))
    mode_w = max(len("MODE"), *(len(p.mode) for p in projects))
    entry_w = max(len("ENTRY"), *(len(p.entry) for p in projects))
    click.echo(
        f"{'NAME':<{name_w}}  {'MODE':<{mode_w}}  {'VENV':<7}  {'ENTRY':<{entry_w}}"
    )
    for p in projects:
        venv_status = "ready" if p.has_venv else "missing"
        click.echo(
            f"{p.name:<{name_w}}  {p.mode:<{mode_w}}  "
            f"{venv_status:<7}  {p.entry:<{entry_w}}"
        )


@main.command(
    "build",
    context_settings={"ignore_unknown_options": True},
    help="Build a project via plyunit-build inside its environment.",
)
@click.argument("target", required=False, default=None)
@click.argument("extra_args", nargs=-1, type=click.UNPROCESSED)
def cmd_build(target: str | None, extra_args: tuple[str, ...]) -> None:
    try:
        if target is not None and target.startswith("-"):
            extra_args = (target, *extra_args)
            target = None
        if extra_args and extra_args[0] == "--":
            extra_args = extra_args[1:]
        repo_root = find_repo_root()
        project = resolve_project(target, repo_root)
        if not project.has_venv:
            _sync_project(project)

        env_root = project.repo_root if project.mode == "workspace" else project.path
        builder_exe = venv_executable(env_root, "plyunit-build")
        if not builder_exe.is_file():
            raise CliError(
                f"plyunit-build is not installed in {project.name}'s environment "
                f"({env_root / '.venv'}). "
                "Add 'plyunit-build' to its dependencies or scaffold "
                "with --include build."
            )

        if project.mode == "workspace":
            cmd = [
                "uv",
                "run",
                "--no-sync",
                "--project",
                str(project.repo_root),
                "plyunit-build",
                "build",
                str(project.path),
                *extra_args,
            ]
            rc = _run_subprocess(cmd, cwd=project.repo_root)
        else:
            cmd = [
                "uv",
                "run",
                "--no-sync",
                "--directory",
                str(project.path),
                "plyunit-build",
                "build",
                ".",
                *extra_args,
            ]
            rc = _run_subprocess(cmd)
    except CliError as exc:
        raise click.ClickException(str(exc)) from exc
    if rc != 0:
        sys.exit(rc)
