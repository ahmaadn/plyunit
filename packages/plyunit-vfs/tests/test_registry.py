"""Tests for VFS global mount registry."""

from pathlib import Path

import pytest

from plyunit_vfs import FolderVFS, get_vfs, is_mounted, mount, reset_vfs


def test_registry_lifecycle(tmp_path: Path) -> None:
    reset_vfs()
    assert not is_mounted()
    with pytest.raises(RuntimeError):
        get_vfs()

    vfs = FolderVFS(tmp_path)
    mount(vfs)
    assert is_mounted()
    assert get_vfs() is vfs

    reset_vfs()
    assert not is_mounted()
