"""Tests for FolderVFS."""

from pathlib import Path

import pytest

from plyunit_vfs import AssetNotFoundError, FolderVFS, PathTraversalError


def test_folder_vfs_reads_and_lists(tmp_path: Path) -> None:
    (tmp_path / "sprites").mkdir()
    (tmp_path / "sprites" / "hero.png").write_bytes(b"PNGDATA")
    (tmp_path / "sprites" / "meta.json").write_text('{"hp": 100}', encoding="utf-8")

    vfs = FolderVFS(tmp_path)
    assert vfs.exists("sprites")
    assert vfs.is_dir("sprites")
    assert vfs.is_file("sprites/hero.png")
    assert not vfs.is_file("sprites/missing.png")
    assert vfs.read_bytes("sprites/hero.png") == b"PNGDATA"
    assert vfs.read_json("sprites/meta.json") == {"hp": 100}
    assert vfs.list_dir("sprites") == ["sprites/hero.png", "sprites/meta.json"]
    assert vfs.glob("sprites", "*.json") == ["sprites/meta.json"]
    assert vfs.resolve_path("sprites/hero.png") == (
        tmp_path / "sprites" / "hero.png"
    ).resolve()


def test_folder_vfs_rejects_traversal_and_missing(tmp_path: Path) -> None:
    vfs = FolderVFS(tmp_path)
    with pytest.raises(PathTraversalError):
        vfs.read_bytes("../secret.txt")
    with pytest.raises(PathTraversalError):
        vfs.read_bytes("C:/Windows/win.ini")
    with pytest.raises(PathTraversalError):
        vfs.read_bytes("a\x00b.txt")
    with pytest.raises(AssetNotFoundError):
        vfs.read_bytes("does_not_exist.bin")
