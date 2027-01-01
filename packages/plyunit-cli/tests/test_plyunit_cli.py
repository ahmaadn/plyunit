"""Unit tests for plyunit-cli."""

from __future__ import annotations

import json
import os
import tomllib
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from plyunit_cli._scaffold import parse_includes, scaffold_project
from plyunit_cli._workspace import (
    CliError,
    find_repo_root,
    is_workspace_member,
    list_projects,
    read_entry_from_build_config,
    resolve_project,
    venv_executable,
)
from plyunit_cli.cli import main


def _make_fake_repo(root: Path, *, members: list[str] | None = None) -> Path:
    members_list = members if members is not None else [
        "packages/plyunit",
        "packages/plyunit-cli",
        "projects/ply-editor",
    ]
    members_toml = ", ".join(f'"{m}"' for m in members_list)
    (root / "packages" / "plyunit" / "src" / "plyunit").mkdir(parents=True)
    (root / "packages" / "plyunit" / "src" / "plyunit" / "__init__.py").write_text(
        "", encoding="utf-8"
    )
    (root / "packages" / "plyunit" / "pyproject.toml").write_text(
        '[project]\nname = "plyunit"\ndependencies = ["raylib>=6.2.0.0", "typing-extensions>=4.16.0", "plyunit-native"]\n',
        encoding="utf-8",
    )
    (root / "packages" / "plyunit-vfs" / "src" / "plyunit_vfs").mkdir(parents=True)
    (root / "packages" / "plyunit-vfs" / "src" / "plyunit_vfs" / "__init__.py").write_text(
        "", encoding="utf-8"
    )
    (root / "pyproject.toml").write_text(
        f'[project]\nname = "plyunit-workspace"\n\n[tool.uv.workspace]\nmembers = [{members_toml}]\n',
        encoding="utf-8",
    )
    (root / "projects").mkdir(exist_ok=True)
    return root


def _make_project(
    project_dir: Path,
    *,
    entry: str = "main.py",
    with_venv: bool = False,
    isolated: bool = False,
    with_builder: bool = False,
) -> Path:
    project_dir.mkdir(parents=True, exist_ok=True)
    (project_dir / entry).parent.mkdir(parents=True, exist_ok=True)
    (project_dir / entry).write_text("print('hi')\n", encoding="utf-8")
    (project_dir / "plyunit-build.json").write_text(
        json.dumps({"entry": entry}), encoding="utf-8"
    )
    if isolated:
        (project_dir / "scripts" / "plyunit").mkdir(parents=True, exist_ok=True)
    if with_venv:
        scripts = project_dir / ".venv" / ("Scripts" if os.name == "nt" else "bin")
        scripts.mkdir(parents=True, exist_ok=True)
        if with_builder:
            exe = venv_executable(project_dir, "plyunit-build")
            exe.write_text("", encoding="utf-8")
    return project_dir


def test_find_repo_root_env_override(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = _make_fake_repo(tmp_path / "repo")
    monkeypatch.setenv("PLYUNIT_ROOT", str(repo))
    assert find_repo_root() == repo.resolve()


def test_find_repo_root_env_override_invalid(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PLYUNIT_ROOT", str(tmp_path / "nope"))
    with pytest.raises(CliError, match="PLYUNIT_ROOT"):
        find_repo_root()


def test_workspace_member_and_resolve(tmp_path: Path) -> None:
    repo = _make_fake_repo(tmp_path / "repo")
    (repo / ".venv").mkdir()
    editor = _make_project(repo / "projects" / "ply-editor")
    game = _make_project(repo / "projects" / "mygame", entry="app/start.py", with_venv=True)
    iso = _make_project(repo / "projects" / "isogame", isolated=True)

    assert is_workspace_member(editor, repo) is True
    assert is_workspace_member(game, repo) is False

    info_editor = resolve_project("ply-editor", repo)
    assert info_editor.mode == "workspace"
    assert info_editor.has_venv is True

    info_game = resolve_project(None, repo, cwd=game)
    assert info_game.mode == "standalone"
    assert info_game.entry == "app/start.py"
    assert info_game.has_venv is True

    info_iso = resolve_project("isogame", repo)
    assert info_iso.mode == "isolated"
    assert info_iso.has_venv is False

    listed = list_projects(repo)
    assert [p.name for p in listed] == ["isogame", "mygame", "ply-editor"]


def test_read_entry_rejects_escape(tmp_path: Path) -> None:
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "plyunit-build.json").write_text(
        json.dumps({"entry": "../evil.py"}), encoding="utf-8"
    )
    with pytest.raises(CliError, match="escapes"):
        read_entry_from_build_config(proj)


def test_parse_includes() -> None:
    assert parse_includes("") == (False, False)
    assert parse_includes("vfs") == (True, False)
    assert parse_includes("build, vfs") == (True, True)
    with pytest.raises(CliError, match="Unknown --include"):
        parse_includes("nope")


def test_scaffold_standalone_with_build(tmp_path: Path) -> None:
    repo = _make_fake_repo(tmp_path / "repo")
    with patch("plyunit_cli._scaffold.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=1)
        proj_dir, warnings = scaffold_project(
            "demo_game",
            repo,
            include_vfs=False,
            include_build=True,
            sync=False,
        )

    assert warnings == []
    assert (proj_dir / "plyunit-build.json").is_file()
    assert (proj_dir / ".gitignore").is_file()
    data = tomllib.loads((proj_dir / "pyproject.toml").read_text(encoding="utf-8"))
    sources = data["tool"]["uv"]["sources"]
    assert sources["plyunit"]["path"] == "../../packages/plyunit"
    assert sources["plyunit-native"]["path"] == "../../packages/plyunit-native"
    assert sources["plyunit-vfs"]["path"] == "../../packages/plyunit-vfs"
    assert sources["plyunit-build"]["path"] == "../../packages/plyunit-build"
    assert data["dependency-groups"]["dev"] == ["plyunit-build"]


def test_scaffold_isolated_uses_external_deps_only(tmp_path: Path) -> None:
    repo = _make_fake_repo(tmp_path / "repo")
    pycache = repo / "packages" / "plyunit" / "src" / "plyunit" / "__pycache__"
    pycache.mkdir()
    (pycache / "x.pyc").write_bytes(b"")

    with patch("plyunit_cli._scaffold.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=1)
        proj_dir, warnings = scaffold_project(
            "iso_demo",
            repo,
            isolated=True,
            include_vfs=True,
            sync=False,
        )

    assert len(warnings) == 1
    assert (proj_dir / "scripts" / "plyunit" / "__init__.py").is_file()
    assert not (proj_dir / "scripts" / "plyunit" / "__pycache__").exists()
    assert (proj_dir / "scripts" / "plyunit_vfs" / "__init__.py").is_file()
    data = tomllib.loads((proj_dir / "pyproject.toml").read_text(encoding="utf-8"))
    deps = data["project"]["dependencies"]
    assert "raylib>=6.2.0.0" in deps
    assert "typing-extensions>=4.16.0" in deps
    assert "plyunit-native" not in deps
    assert "sources" not in data.get("tool", {}).get("uv", {})


def test_cli_run_and_build_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _make_fake_repo(tmp_path / "repo")
    (repo / ".venv").mkdir()
    editor = _make_project(repo / "projects" / "ply-editor")
    game = _make_project(
        repo / "projects" / "mygame",
        entry="src/run.py",
        with_venv=True,
        with_builder=True,
    )
    un_synced = _make_project(repo / "projects" / "fresh", with_venv=False)
    monkeypatch.setenv("PLYUNIT_ROOT", str(repo))

    runner = CliRunner()

    with patch("plyunit_cli.cli.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0)

        # Standalone project run from anywhere
        res = runner.invoke(main, ["run", "mygame", "--flag"])
        assert res.exit_code == 0, res.output
        assert mock_run.call_args.args[0] == [
            "uv",
            "run",
            "--no-sync",
            "--directory",
            str(game.resolve()),
            "python",
            "src/run.py",
            "--flag",
        ]

        # Workspace member uses root --project and cwd=<editor>
        mock_run.reset_mock()
        res = runner.invoke(main, ["run", "ply-editor"])
        assert res.exit_code == 0, res.output
        assert mock_run.call_args.args[0] == [
            "uv",
            "run",
            "--no-sync",
            "--project",
            str(repo.resolve()),
            "python",
            "main.py",
        ]
        assert mock_run.call_args.kwargs["cwd"] == editor.resolve()

        # Missing venv triggers auto-sync before run
        mock_run.reset_mock()
        res = runner.invoke(main, ["run", "fresh"])
        assert res.exit_code == 0, res.output
        assert mock_run.call_count == 2
        assert mock_run.call_args_list[0].args[0] == [
            "uv",
            "sync",
            "--directory",
            str(un_synced.resolve()),
        ]

        # build --dry-run from inside project folder treats --dry-run as extra arg
        mock_run.reset_mock()
        monkeypatch.chdir(game)
        res = runner.invoke(main, ["build", "--dry-run"])
        assert res.exit_code == 0, res.output
        assert mock_run.call_args.args[0] == [
            "uv",
            "run",
            "--no-sync",
            "--directory",
            str(game.resolve()),
            "plyunit-build",
            "build",
            ".",
            "--dry-run",
        ]

    # list command shows modes and venv status
    res = runner.invoke(main, ["list"])
    assert res.exit_code == 0, res.output
    assert "mygame" in res.output
    assert "standalone" in res.output
    assert "ply-editor" in res.output
    assert "workspace" in res.output
    assert "missing" in res.output


def test_cli_verify_and_init_commands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _make_fake_repo(tmp_path / "repo")
    monkeypatch.setenv("PLYUNIT_ROOT", str(repo))
    runner = CliRunner()

    # verify fails fast when root .venv is missing
    res = runner.invoke(main, ["verify"])
    assert res.exit_code != 0
    assert "plyunit-cli init" in res.output

    # verify delegates to root workspace python <probe> once .venv exists
    (repo / ".venv").mkdir()
    with patch("plyunit_cli._verify.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0)
        res = runner.invoke(main, ["verify"])
        assert res.exit_code == 0, res.output
        cmd = mock_run.call_args.args[0]
        assert cmd[:6] == [
            "uv",
            "run",
            "--no-sync",
            "--project",
            str(repo.resolve()),
            "python",
        ]
        assert cmd[6].endswith("_verify_probe.py")

    # init runs git check, uv sync, verify, and optional example args
    with (
        patch("plyunit_cli._verify._configure_git_hooks") as mock_hooks,
        patch("plyunit_cli._verify.subprocess.run") as mock_run,
    ):
        mock_run.return_value = MagicMock(returncode=0)
        res = runner.invoke(main, ["init", "--shapes"])
        assert res.exit_code == 0, res.output
        mock_hooks.assert_called_once_with(repo.resolve())
        calls = [c.args[0] for c in mock_run.call_args_list]
        assert calls[0] == ["uv", "sync", "--directory", str(repo.resolve())]
        assert calls[1][:6] == [
            "uv",
            "run",
            "--no-sync",
            "--project",
            str(repo.resolve()),
            "python",
        ]
        assert calls[1][6].endswith("_verify_probe.py")
        assert calls[2] == [
            "uv",
            "run",
            "--no-sync",
            "--project",
            str(repo.resolve()),
            "python",
            "examples/cli.py",
            "--shapes",
        ]


def test_cli_lazy_examples_and_benchmarks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = _make_fake_repo(tmp_path / "repo")
    (repo / ".venv").mkdir()
    monkeypatch.setenv("PLYUNIT_ROOT", str(repo))
    runner = CliRunner()

    # Absent: hidden from --help, clear error when invoked directly
    help_absent = runner.invoke(main, ["--help"])
    assert help_absent.exit_code == 0
    assert "example" not in help_absent.output
    assert "benchmark" not in help_absent.output

    ex_absent = runner.invoke(main, ["example"])
    assert ex_absent.exit_code != 0
    assert "not available" in ex_absent.output

    bm_absent = runner.invoke(main, ["benchmark"])
    assert bm_absent.exit_code != 0
    assert "not available" in bm_absent.output

    # Present: visible in --help and dynamically discovered
    examples_cli = repo / "examples" / "cli.py"
    examples_cli.parent.mkdir()
    examples_cli.write_text("", encoding="utf-8")
    bench_dir = repo / "benchmarks"
    bench_dir.mkdir()
    (bench_dir / "bunny_benchmark.py").write_text("", encoding="utf-8")
    (bench_dir / "report_paths.py").write_text("", encoding="utf-8")
    node_bench = bench_dir / "node_benchmark"
    node_bench.mkdir()
    (node_bench / "main.py").write_text("", encoding="utf-8")

    help_present = runner.invoke(main, ["--help"])
    assert help_present.exit_code == 0
    assert "example" in help_present.output
    assert "benchmark" in help_present.output

    bm_list = runner.invoke(main, ["benchmark"])
    assert bm_list.exit_code == 0, bm_list.output
    assert "bunny" in bm_list.output
    assert "node" in bm_list.output
    assert "report_paths" not in bm_list.output

    with patch("plyunit_cli._extras.subprocess.run") as mock_run:
        mock_run.return_value = MagicMock(returncode=0)

        # example with no args defaults to --list
        res = runner.invoke(main, ["example"])
        assert res.exit_code == 0, res.output
        assert mock_run.call_args.args[0] == [
            "uv",
            "run",
            "--no-sync",
            "--project",
            str(repo.resolve()),
            "python",
            str(examples_cli.resolve()),
            "--list",
        ]

        # example forwards flags cleanly
        res = runner.invoke(main, ["example", "--shapes"])
        assert res.exit_code == 0, res.output
        assert mock_run.call_args.args[0][-1] == "--shapes"

        # benchmark runs module via -m
        res = runner.invoke(main, ["benchmark", "bunny", "--bunnies", "100"])
        assert res.exit_code == 0, res.output
        assert mock_run.call_args.args[0] == [
            "uv",
            "run",
            "--no-sync",
            "--project",
            str(repo.resolve()),
            "python",
            "-m",
            "benchmarks.bunny_benchmark",
            "--bunnies",
            "100",
        ]

        # directory benchmark runs benchmarks.<dir>.main
        res = runner.invoke(main, ["benchmark", "node"])
        assert res.exit_code == 0, res.output
        assert mock_run.call_args.args[0] == [
            "uv",
            "run",
            "--no-sync",
            "--project",
            str(repo.resolve()),
            "python",
            "-m",
            "benchmarks.node_benchmark.main",
        ]

    # unknown benchmark fails cleanly with available names
    unknown = runner.invoke(main, ["benchmark", "does-not-exist"])
    assert unknown.exit_code != 0
    assert "bunny" in unknown.output


def test_verify_probe_platform_detection() -> None:
    from plyunit_cli._verify_probe import _build_config

    win_script, win_hints = _build_config("win32")
    assert win_script == "./scripts/build_native_wsl.sh"
    assert "_native.pyd" in win_hints
    assert "--rapier" in win_hints
    assert "--imgui" in win_hints

    linux_script, linux_hints = _build_config("linux")
    assert linux_script == "./scripts/build_native_linux.sh"
    assert "_native.abi3.so" in linux_hints
    assert "--rapier" in linux_hints
    assert "--imgui" in linux_hints

    other_script, other_hints = _build_config("darwin")
    assert other_script is None
    assert "darwin" in other_hints



