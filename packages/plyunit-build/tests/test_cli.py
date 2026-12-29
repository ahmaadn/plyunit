"""Tests for plyunit-build Click CLI commands."""

from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from plyunit_build.cli import main as cli_main


def _setup_project(root: Path) -> Path:
    (root / "main.py").write_text("def main(): pass\n", encoding="utf-8")
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "hello.txt").write_text("hello " * 50, encoding="utf-8")
    return root


def test_cli_init_error_on_existing_config(tmp_path: Path) -> None:
    proj = _setup_project(tmp_path)
    runner = CliRunner()
    res1 = runner.invoke(cli_main, ["init", str(proj)])
    assert res1.exit_code == 0
    assert "Created" in res1.output

    res2 = runner.invoke(cli_main, ["init", str(proj)])
    assert res2.exit_code != 0
    assert "already exists" in res2.output


def test_cli_build_dry_run_and_error(tmp_path: Path) -> None:
    proj = _setup_project(tmp_path)
    runner = CliRunner()
    res = runner.invoke(
        cli_main,
        [
            "build",
            str(proj),
            "--mode",
            "standalone",
            "--compiler",
            "mingw64",
            "--compression",
            "zlib",
            "--encryption",
            "none",
            "--no-console",
            "--dry-run",
        ],
    )
    assert res.exit_code == 0
    assert "Packed 1 entries" in res.output
    assert "Nuitka command (dry-run):" in res.output

    # Missing config file triggers BuildError -> ClickException.
    res_err = runner.invoke(
        cli_main,
        ["build", str(proj), "--config", str(proj / "missing.json"), "--dry-run"],
    )
    assert res_err.exit_code != 0


def test_cli_pack_and_inspect(tmp_path: Path) -> None:
    proj = _setup_project(tmp_path)
    pak = tmp_path / "assets.pak"
    runner = CliRunner()

    res_pack = runner.invoke(
        cli_main,
        ["pack", str(proj / "data"), "-o", str(pak), "--compression", "zlib"],
    )
    assert res_pack.exit_code == 0
    assert "Packed 1 entries" in res_pack.output

    res_inspect = runner.invoke(cli_main, ["inspect", str(pak), "--verify"])
    assert res_inspect.exit_code == 0
    assert "hello.txt" in res_inspect.output
    assert "Total entries: 1" in res_inspect.output

    # Encryption without key fails cleanly.
    res_err = runner.invoke(
        cli_main,
        ["pack", str(proj / "data"), "-o", str(pak), "--encryption", "xor"],
    )
    assert res_err.exit_code != 0

    # Corrupt pak inspect fails cleanly.
    bad_pak = tmp_path / "bad.pak"
    bad_pak.write_bytes(b"not a pak")
    res_bad = runner.invoke(cli_main, ["inspect", str(bad_pak), "--verify"])
    assert res_bad.exit_code != 0
