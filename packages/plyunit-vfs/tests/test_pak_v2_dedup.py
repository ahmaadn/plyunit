"""Tests for PLYP v2 content-addressable blob deduplication and AAD."""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path

import pytest

from plyunit_build.packer import inspect_pak, pack_directory
from plyunit_vfs import FolderVFS, LayeredVFS, PakFormatError, PakVFS
from plyunit_vfs._format import MAGIC


def test_pak_v2_deduplicates_identical_blobs(tmp_path: Path) -> None:
    src = tmp_path / "assets"
    (src / "a").mkdir(parents=True)
    (src / "b").mkdir(parents=True)
    payload = b"\x89PNG" + b"Z" * 1024
    unique = b"unique-data-123"
    (src / "a" / "copy1.png").write_bytes(payload)
    (src / "b" / "copy2.png").write_bytes(payload)
    (src / "other.bin").write_bytes(unique)

    pak = tmp_path / "dedup.pak"
    res = pack_directory(src, pak, compression="none")
    assert res.entry_count == 3
    assert res.blob_count == 2
    assert res.deduped_entries == 1
    assert res.deduped_bytes == len(payload)
    assert res.duplicate_groups == (("a/copy1.png", "b/copy2.png"),)

    with PakVFS(pak) as vfs:
        assert vfs.read_bytes("a/copy1.png") == payload
        assert vfs.read_bytes("b/copy2.png") == payload
        assert vfs.read_bytes("other.bin") == unique
        assert vfs.content_hash("a/copy1.png") == hashlib.sha256(payload).digest()
        assert vfs.content_hash("b/copy2.png") == vfs.content_hash("a/copy1.png")
        assert vfs.content_hash("other.bin") == hashlib.sha256(unique).digest()

    info = inspect_pak(pak, verify=True)
    assert len(info) == 3
    assert info[0]["blob_id"] == info[1]["blob_id"]
    assert info[0]["content_hash"] == hashlib.sha256(payload).hexdigest()[:12]


def test_pak_v2_dedup_aes256gcm_shared_blob_aad(tmp_path: Path) -> None:
    pytest.importorskip("cryptography")
    src = tmp_path / "assets"
    src.mkdir()
    shared = b"secret-shared-payload-" * 40
    (src / "first.dat").write_bytes(shared)
    (src / "second.dat").write_bytes(shared)

    pak = tmp_path / "aes_dedup.pak"
    res = pack_directory(src, pak, compression="zlib", encryption="aes256gcm", key=b"k")
    assert res.entry_count == 2
    assert res.blob_count == 1
    assert res.deduped_entries == 1

    with PakVFS(pak, key=b"k") as vfs:
        assert vfs.read_bytes("first.dat") == shared
        assert vfs.read_bytes("second.dat") == shared


def test_pak_v2_rejects_v1_header(tmp_path: Path) -> None:
    v1_header = struct.pack("<4sHHIQQI", MAGIC, 1, 0, 0, 32, 0, 0) + b"\x00" * 16
    pak = tmp_path / "old_v1.pak"
    pak.write_bytes(v1_header)
    with pytest.raises(PakFormatError, match="Unsupported PAK version: 1"):
        PakVFS(pak)


def test_layered_vfs_content_hash_uses_winning_layer(tmp_path: Path) -> None:
    base = tmp_path / "base"
    patch = tmp_path / "patch"
    base.mkdir()
    patch.mkdir()
    (base / "f.bin").write_bytes(b"base")
    (patch / "f.bin").write_bytes(b"patch")
    patch_pak = tmp_path / "patch.pak"
    pack_directory(patch, patch_pak, compression="none")

    with LayeredVFS() as vfs:
        vfs.add("base", FolderVFS(base), priority=0)
        assert vfs.content_hash("f.bin") is None
        vfs.add("patch", PakVFS(patch_pak), priority=10)
        assert vfs.content_hash("f.bin") == hashlib.sha256(b"patch").digest()
