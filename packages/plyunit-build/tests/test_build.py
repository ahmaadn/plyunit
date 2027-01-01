"""Tests for codegen, packer exclusion, and Nuitka command builder."""

import sys
from pathlib import Path

import pytest

from plyunit_build.codegen import entry_to_module, render_entry_wrapper
from plyunit_build.config import BuildConfig
from plyunit_build.exceptions import ConfigError
from plyunit_build.nuitka import (
    build_nuitka_command,
    detect_project_features,
    resolve_excludes,
    resolve_output_name,
)
from plyunit_build.packer import inspect_pak, pack_directory


def test_codegen_custom_entry_and_safe_repr() -> None:
    cfg = BuildConfig(
        entry="src/game_entry.py",
        entry_callable="start",
        pak_name="game.pak",
        verify_crc=True,
        verify_toc_hash=False,
    )
    src = render_entry_wrapper(cfg, key=b"k", isolated=True)
    assert "'src.game_entry'" in src
    assert "'start'" in src
    assert "'game.pak'" in src
    assert "scripts_dir = exe_dir / \"scripts\"" in src
    compile(src, "_plyunit_entry.py", "exec")

    with pytest.raises(ConfigError):
        entry_to_module("../escape.py")
    with pytest.raises(ConfigError, match=r"\.py"):
        entry_to_module("src/game.txt")
    with pytest.raises(ConfigError, match="valid Python module"):
        entry_to_module("src/not-a-module.py")


def test_nuitka_command_explicit_flags(tmp_path: Path) -> None:
    cfg = BuildConfig(
        entry="app.py",
        mode="onefile",
        compiler="mingw64",
        jobs=8,
        lto="yes",
        console=False,
        onefile_no_compression=True,
        product_name="MyGame",
        nuitka_args=["--show-progress"],
    )
    cmd = build_nuitka_command(tmp_path, tmp_path / ".build" / "_plyunit_entry.py", cfg)
    assert "--onefile" in cmd
    assert "--mingw64" in cmd
    assert "--jobs=8" in cmd
    assert "--lto=yes" in cmd
    assert "--windows-console-mode=disable" in cmd
    assert "--onefile-no-compression" in cmd
    assert "--product-name=MyGame" in cmd
    assert "--include-module=plyunit._native" in cmd
    assert "--include-package=plyunit_vfs" in cmd
    assert "--show-progress" in cmd


def test_packer_exclude_and_inspect(tmp_path: Path) -> None:
    src = tmp_path / "assets"
    src.mkdir()
    (src / "hero.png").write_bytes(b"PNG")
    (src / "hero.psd").write_bytes(b"PSD")
    pak = tmp_path / "out.pak"
    pack_directory(src, pak, exclude=["*.psd"])
    items = inspect_pak(pak, verify=True)
    assert [i["path"] for i in items] == ["hero.png"]


def test_resolve_output_name_precedence(tmp_path: Path) -> None:
    proj = tmp_path / "my-folder-name"
    proj.mkdir()
    ext = ".exe" if sys.platform == "win32" else ""

    # Explicit output_name wins.
    cfg = BuildConfig(output_name="Custom.exe")
    assert resolve_output_name(proj, cfg) == "Custom.exe"

    # Fallback to folder name when pyproject.toml is absent.
    cfg = BuildConfig()
    assert resolve_output_name(proj, cfg) == f"my-folder-name{ext}"

    # pyproject.toml [project].name wins over folder name.
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "space-shooter"\nversion = "0.1.0"\n',
        encoding="utf-8",
    )
    assert resolve_output_name(proj, cfg) == f"space-shooter{ext}"


def test_detect_project_features_hybrid(tmp_path: Path) -> None:
    proj = tmp_path / "game"
    proj.mkdir()
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "game"\ndependencies = ["plyunit[imgui]", "plyunit-vfs"]\n',
        encoding="utf-8",
    )
    assert detect_project_features(proj, BuildConfig()) == {"imgui"}

    (proj / "pyproject.toml").write_text(
        '[project]\nname = "game"\ndependencies = ["plyunit[all]"]\n',
        encoding="utf-8",
    )
    assert detect_project_features(proj, BuildConfig()) == {"imgui"}

    (proj / "pyproject.toml").write_text(
        '[project]\nname = "game"\ndependencies = ["plyunit", "imgui-bundle>=1.92"]\n',
        encoding="utf-8",
    )
    assert detect_project_features(proj, BuildConfig()) == {"imgui"}

    (proj / "pyproject.toml").write_text(
        '[project]\nname = "game"\ndependencies = ["plyunit"]\n',
        encoding="utf-8",
    )
    assert detect_project_features(proj, BuildConfig(features=["imgui"])) == {"imgui"}


def test_resolve_excludes_and_overrides(tmp_path: Path) -> None:
    proj = tmp_path / "vfs-demo"
    proj.mkdir()
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "vfs-demo"\ndependencies = ["plyunit", "plyunit-vfs"]\n',
        encoding="utf-8",
    )

    # Default minimal build excludes optional engine extras, unused VFS deps, and stdlib dev tools.
    nofollow, flags = resolve_excludes(proj, BuildConfig())
    for expected in (
        "plyunit.services.imgui",
        "imgui_bundle",
        "OpenGL",
        "zstandard",
        "cryptography",
        "pytest",
        "tkinter",
    ):
        assert expected in nofollow
    assert "--noinclude-pytest-mode=nofollow" in flags
    assert "--noinclude-unittest-mode=nofollow" in flags
    assert "cffi" not in nofollow

    # Enabling zstd + aes256gcm + imgui keeps their dependencies.
    cfg = BuildConfig(compression="zstd", encryption="aes256gcm", features=["imgui"])
    nofollow, _ = resolve_excludes(proj, cfg)
    assert "zstandard" not in nofollow
    assert "cryptography" not in nofollow
    assert "imgui_bundle" not in nofollow
    assert "plyunit.services.imgui" not in nofollow

    # Explicit include_packages overrides default exclude and anti-bloat flag.
    cfg = BuildConfig(include_packages=["pytest", "imgui_bundle"])
    nofollow, flags = resolve_excludes(proj, cfg)
    assert "pytest" not in nofollow
    assert "imgui_bundle" not in nofollow
    assert "--noinclude-pytest-mode=nofollow" not in flags

    # exclude_defaults=False drops stdlib defaults and anti-bloat flags.
    cfg = BuildConfig(exclude_defaults=False, nofollow_imports=["custom_mod"])
    nofollow, flags = resolve_excludes(proj, cfg)
    assert "tkinter" not in nofollow
    assert flags == []
    assert "custom_mod" in nofollow
    assert "imgui_bundle" in nofollow


def test_nuitka_command_standalone_names_and_excludes(tmp_path: Path) -> None:
    proj = tmp_path / "demo"
    proj.mkdir()
    (proj / "pyproject.toml").write_text(
        '[project]\nname = "vfs-demo"\ndependencies = ["plyunit", "plyunit-vfs"]\n',
        encoding="utf-8",
    )
    cfg = BuildConfig(entry="main.py", mode="standalone")
    cmd = build_nuitka_command(proj, proj / ".build" / "_plyunit_entry.py", cfg)
    ext = ".exe" if sys.platform == "win32" else ""
    assert f"--output-filename=vfs-demo{ext}" in cmd
    assert "--output-folder-name=vfs-demo" in cmd
    assert "--include-package=plyunit_vfs" in cmd
    assert "--nofollow-import-to=imgui_bundle" in cmd
    assert "--noinclude-pytest-mode=nofollow" in cmd


def test_packer_rejects_escaping_symlink(tmp_path: Path) -> None:
    from plyunit_build.exceptions import BuildError

    outside = tmp_path / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    src = tmp_path / "assets"
    src.mkdir()
    link = src / "escape.txt"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("Symlink creation requires elevated privileges on this OS")

    with pytest.raises(BuildError, match="Symlink escapes"):
        pack_directory(src, tmp_path / "out.pak")


def test_run_build_dry_run_warns_and_redacts_key(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from plyunit_build.nuitka import run_build

    (tmp_path / "main.py").write_text("def main(): pass\n", encoding="utf-8")
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "a.txt").write_text("hello", encoding="utf-8")
    cfg = BuildConfig(encryption="xor")
    run_build(tmp_path, cfg, key=b"super-secret-key", dry_run=True)

    err = capsys.readouterr().err
    assert "embeds the key" in err
    wrapper_text = (tmp_path / ".build" / "_plyunit_entry.py").read_text(
        encoding="utf-8"
    )
    assert "super-secret-key" not in wrapper_text


def test_packer_edge_cases(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import types

    from plyunit_build.exceptions import BuildError

    src = tmp_path / "assets"
    src.mkdir()
    (src / "a.txt").write_text("x" * 200, encoding="utf-8")
    (src / "empty.txt").write_bytes(b"")
    (src / ".gitkeep").write_bytes(b"")
    (src / "subdir").mkdir()
    out = tmp_path / "out.pak"

    # Missing source directory.
    with pytest.raises(BuildError, match="Source directory not found"):
        pack_directory(tmp_path / "nope", out)

    # Encryption requires key.
    with pytest.raises(BuildError, match="requires a key"):
        pack_directory(src, out, encryption="xor")

    # Unsupported compression.
    with pytest.raises(BuildError, match="Unsupported compression"):
        pack_directory(src, out, compression="brotli")

    # Compression="none" succeeds and skips .gitkeep / dirs.
    res = pack_directory(src, out, compression="none")
    assert res.entry_count == 2
    assert [i["path"] for i in inspect_pak(out, verify=True)] == ["a.txt", "empty.txt"]

    # max_entry_bytes limit.
    with pytest.raises(BuildError, match="max_entry_size"):
        pack_directory(src, out, max_entry_bytes=10)

    # Fake zstandard module to test zstd branch without requiring optional dep.
    fake_zstd = types.ModuleType("zstandard")

    class _FakeCompressor:
        def __init__(self, level: int = 3) -> None:
            self.level = level

        def compress(self, data: bytes) -> bytes:
            return b"Z" * max(1, len(data) // 10)

    fake_zstd.ZstdCompressor = _FakeCompressor  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "zstandard", fake_zstd)
    res_zstd = pack_directory(src, out, compression="zstd")
    assert res_zstd.entry_count == 2


def test_packer_cleans_tmp_and_enforces_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import plyunit_build.packer as packer_mod
    from plyunit_build.exceptions import BuildError

    src = tmp_path / "assets"
    src.mkdir()
    big = src / "big.bin"
    big.write_bytes(b"x" * 64)
    out = tmp_path / "out.pak"
    tmp_out = out.with_suffix(out.suffix + ".tmp")

    # Reject oversized file via stat() without reading its contents into RAM.
    def _fail_read_bytes(self: Path) -> bytes:
        raise AssertionError("read_bytes should not be called for oversized file")

    monkeypatch.setattr(Path, "read_bytes", _fail_read_bytes)
    with pytest.raises(BuildError, match="max_entry_size"):
        pack_directory(src, out, max_entry_bytes=16)
    assert not tmp_out.exists()
    monkeypatch.undo()

    # Reject path length exceeding DEFAULT_MAX_PATH_LEN.
    monkeypatch.setattr(packer_mod, "DEFAULT_MAX_PATH_LEN", 3)
    with pytest.raises(BuildError, match="max length"):
        pack_directory(src, out)
    monkeypatch.undo()

    # Reject entry count exceeding DEFAULT_MAX_ENTRY_COUNT.
    (src / "second.bin").write_bytes(b"y")
    monkeypatch.setattr(packer_mod, "DEFAULT_MAX_ENTRY_COUNT", 1)
    with pytest.raises(BuildError, match="Too many assets"):
        pack_directory(src, out)
    monkeypatch.undo()

    # Unlink .tmp when write/replace raises unexpectedly.
    def _boom(*_args: object, **_kwargs: object) -> tuple[bytes, int]:
        raise RuntimeError("boom")

    monkeypatch.setattr(packer_mod, "_compress", _boom)
    with pytest.raises(RuntimeError, match="boom"):
        pack_directory(src, out)
    assert not tmp_out.exists()


def test_assets_mode_folder_skips_pak_and_vfs(tmp_path: Path) -> None:
    from plyunit_build.nuitka import run_build

    proj = tmp_path / "editor"
    proj.mkdir()
    (proj / "main.py").write_text("def main(): pass\n", encoding="utf-8")
    (proj / "data").mkdir()
    (proj / "data" / "font.ttf").write_bytes(b"TTF")

    # Wrapper omits plyunit_vfs/PakVFS/pak_path and still compiles.
    cfg = BuildConfig(
        entry="main.py",
        assets_mode="folder",
        compression="zstd",
        encryption="aes256gcm",
    )
    src = render_entry_wrapper(cfg, key=b"secret", isolated=False)
    assert "plyunit_vfs" not in src
    assert "PakVFS" not in src
    assert "pak_path" not in src
    assert "from pathlib import Path" not in src
    compile(src, "_plyunit_entry.py", "exec")

    # Isolated folder mode keeps scripts_dir setup without PakVFS.
    src_iso = render_entry_wrapper(cfg, isolated=True)
    assert "plyunit_vfs" not in src_iso
    assert 'scripts_dir = exe_dir / "scripts"' in src_iso
    compile(src_iso, "_plyunit_entry.py", "exec")

    # Nuitka command omits --include-package=plyunit_vfs and excludes VFS deps.
    cmd = build_nuitka_command(proj, proj / ".build" / "_plyunit_entry.py", cfg)
    assert "--include-package=plyunit_vfs" not in cmd
    assert "--nofollow-import-to=plyunit_vfs" in cmd
    assert "--nofollow-import-to=zstandard" in cmd
    assert "--nofollow-import-to=cryptography" in cmd

    # Explicit include_packages overrides plyunit_vfs exclusion.
    cfg_keep = BuildConfig(
        entry="main.py",
        assets_mode="folder",
        include_packages=["plyunit_vfs"],
    )
    nofollow_keep, _ = resolve_excludes(proj, cfg_keep)
    assert "plyunit_vfs" not in nofollow_keep

    # run_build returns None pack_result and writes no .pak archive.
    pack_result, _ = run_build(proj, cfg, key=b"secret", dry_run=True)
    assert pack_result is None
    assert not (proj / "dist" / cfg.pak_name).exists()
