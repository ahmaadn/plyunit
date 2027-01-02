"""Tests for PakReader, PakVFS, integrity checks, XOR, and security guards."""

from pathlib import Path

import pytest

from plyunit_build.packer import pack_directory
from plyunit_vfs import (
    AssetNotFoundError,
    PakFormatError,
    PakIntegrityError,
    PakVFS,
    PathTraversalError,
)
from plyunit_vfs._format import CODEC_NONE, CODEC_ZLIB, HEADER_STRUCT


def _make_sample_assets(root: Path) -> Path:
    data = root / "data"
    (data / "sprites").mkdir(parents=True)
    (data / "sprites" / "hero.png").write_bytes(b"\x89PNG" + b"A" * 200)
    (data / "config.json").write_text('{"title": "demo", "pad": "' + "x" * 200 + '"}', encoding="utf-8")
    return data


def test_pak_roundtrip_and_smart_skip(tmp_path: Path) -> None:
    src = _make_sample_assets(tmp_path)
    pak = tmp_path / "data.pak"
    res = pack_directory(src, pak, compression="zlib")
    assert res.entry_count == 2

    with PakVFS(pak) as vfs:
        assert vfs.exists("sprites")
        assert vfs.is_dir("sprites")
        assert vfs.is_file("sprites/hero.png")
        assert vfs.list_dir("sprites") == ["sprites/hero.png"]
        assert vfs.glob("", "*.json") == ["config.json"]
        assert vfs.resolve_path("config.json") is None
        assert vfs.read_bytes("sprites/hero.png") == b"\x89PNG" + b"A" * 200
        assert vfs.read_json("config.json")["title"] == "demo"
        # PNG skips compression; repetitive JSON uses zlib.
        assert vfs._reader.entries["sprites/hero.png"].codec == CODEC_NONE
        assert vfs._reader.entries["config.json"].codec == CODEC_ZLIB


def test_pak_xor_obfuscation_and_wrong_key(tmp_path: Path) -> None:
    src = _make_sample_assets(tmp_path)
    pak = tmp_path / "secret.pak"
    pack_directory(src, pak, compression="zlib", encryption="xor", key=b"my-key")

    with pytest.raises(PakFormatError):
        PakVFS(pak)

    with PakVFS(pak, key=b"wrong-key") as bad:
        with pytest.raises(PakIntegrityError):
            bad.read_bytes("sprites/hero.png")

    with PakVFS(pak, key=b"my-key") as good:
        assert good.read_bytes("sprites/hero.png") == b"\x89PNG" + b"A" * 200


def test_pak_tamper_detection_and_traversal(tmp_path: Path) -> None:
    src = _make_sample_assets(tmp_path)
    pak = tmp_path / "data.pak"
    pack_directory(src, pak, compression="none", verify_toc_hash=True)

    raw = bytearray(pak.read_bytes())
    raw[HEADER_STRUCT.size] ^= 0xFF
    corrupt = tmp_path / "corrupt.pak"
    corrupt.write_bytes(raw)

    with PakVFS(corrupt, verify_crc=True) as vfs:
        with pytest.raises(PakIntegrityError):
            vfs.read_bytes("config.json")

    # Flip TOC hash byte at end of file.
    raw2 = bytearray(pak.read_bytes())
    raw2[-1] ^= 0xFF
    bad_toc = tmp_path / "bad_toc.pak"
    bad_toc.write_bytes(raw2)
    with pytest.raises(PakIntegrityError):
        PakVFS(bad_toc, verify_toc_hash=True)

    with PakVFS(pak) as vfs:
        with pytest.raises(PathTraversalError):
            vfs.read_bytes("../evil.txt")
        with pytest.raises(AssetNotFoundError):
            vfs.read_bytes("nope.bin")


def test_layered_vfs_priority_override_and_unmount(tmp_path: Path) -> None:
    from plyunit_vfs import FolderVFS, LayeredVFS

    base_dir = tmp_path / "base"
    patch_dir = tmp_path / "patch"
    base_dir.mkdir()
    patch_dir.mkdir()
    (base_dir / "a.txt").write_text("base-a", encoding="utf-8")
    (base_dir / "b.txt").write_text("base-b", encoding="utf-8")
    (patch_dir / "b.txt").write_text("patch-b", encoding="utf-8")
    (patch_dir / "c.txt").write_text("patch-c", encoding="utf-8")

    with LayeredVFS() as vfs:
        vfs.add("base", FolderVFS(base_dir), priority=0)
        vfs.add("patch", FolderVFS(patch_dir), priority=10)
        assert vfs.layers == ("patch", "base")
        assert vfs.read_text("a.txt") == "base-a"
        assert vfs.read_text("b.txt") == "patch-b"
        assert vfs.read_text("c.txt") == "patch-c"
        assert vfs.list_dir("") == ["a.txt", "b.txt", "c.txt"]
        assert vfs.glob("", "*.txt") == ["a.txt", "b.txt", "c.txt"]
        assert vfs.remove("patch") is True
        assert vfs.remove("patch") is False
        assert vfs.read_text("b.txt") == "base-b"
        assert not vfs.exists("c.txt")


def test_pak_max_entry_bytes_and_raw_size_mismatch(tmp_path: Path) -> None:
    src = _make_sample_assets(tmp_path)
    pak = tmp_path / "data.pak"
    pack_directory(src, pak, compression="zlib")

    with pytest.raises(PakIntegrityError, match="exceeds max allowed size"):
        PakVFS(pak, max_entry_bytes=16)

    # Tamper with raw_size in the TOC (shrink expected size by 10 bytes) to simulate
    # a decompression-bomb / size-mismatch payload.
    from plyunit_vfs._format import (
        BLOB_RECORD_STRUCT,
        HEADER_STRUCT,
    )

    data = bytearray(pak.read_bytes())
    _, _, _, blob_count, _, index_offset, _, _ = HEADER_STRUCT.unpack_from(data, 0)
    # Find the blob record for config.json.
    blob_id = 0
    pos = index_offset + blob_count * BLOB_RECORD_STRUCT.size
    from plyunit_vfs._format import ENTRY_FIXED_STRUCT, PATH_LEN_STRUCT

    while pos < len(data):
        (path_len,) = PATH_LEN_STRUCT.unpack_from(data, pos)
        pos += PATH_LEN_STRUCT.size
        entry_path = data[pos : pos + path_len].decode("utf-8")
        pos += path_len
        (bid,) = ENTRY_FIXED_STRUCT.unpack_from(data, pos)
        pos += ENTRY_FIXED_STRUCT.size
        if entry_path == "config.json":
            blob_id = bid
            break
    blob_pos = index_offset + blob_id * BLOB_RECORD_STRUCT.size
    offset, stored_size, raw_size, codec, crc, content_hash = (
        BLOB_RECORD_STRUCT.unpack_from(data, blob_pos)
    )
    BLOB_RECORD_STRUCT.pack_into(
        data,
        blob_pos,
        offset,
        stored_size,
        raw_size - 10,
        codec,
        crc,
        content_hash,
    )
    bomb_pak = tmp_path / "bomb.pak"
    bomb_pak.write_bytes(data)

    with PakVFS(bomb_pak, verify_toc_hash=False) as vfs:
        with pytest.raises(PakIntegrityError, match="bomb|Size mismatch|mismatch"):
            vfs.read_bytes("config.json")


def test_pak_zstd_optional_roundtrip(tmp_path: Path) -> None:
    pytest.importorskip("zstandard")
    src = _make_sample_assets(tmp_path)
    pak = tmp_path / "zstd.pak"
    pack_directory(src, pak, compression="zstd")
    with PakVFS(pak) as vfs:
        assert vfs.read_json("config.json")["title"] == "demo"


def test_pak_aes256gcm_optional_roundtrip_and_tamper(tmp_path: Path) -> None:
    pytest.importorskip("cryptography")
    src = _make_sample_assets(tmp_path)
    pak = tmp_path / "aes.pak"
    pack_directory(src, pak, compression="zlib", encryption="aes256gcm", key=b"secret")

    with pytest.raises(PakIntegrityError, match="TOC digest"):
        PakVFS(pak, key=b"wrong")

    with PakVFS(pak, key=b"wrong", verify_toc_hash=False) as bad:
        with pytest.raises(PakIntegrityError):
            bad.read_bytes("config.json")

    raw = bytearray(pak.read_bytes())
    raw[HEADER_STRUCT.size + 4] ^= 0xAA
    tampered = tmp_path / "aes_tampered.pak"
    tampered.write_bytes(raw)
    with PakVFS(tampered, key=b"secret") as vfs:
        with pytest.raises(PakIntegrityError):
            vfs.read_bytes("config.json")

    with PakVFS(pak, key=b"secret") as good:
        assert good.read_json("config.json")["title"] == "demo"


def test_pak_and_folder_glob_consistency(tmp_path: Path) -> None:
    from plyunit_vfs import FolderVFS

    src = _make_sample_assets(tmp_path)
    (src / "sprites" / "sub").mkdir()
    (src / "sprites" / "sub" / "boss.png").write_bytes(b"\x89PNG" + b"B" * 20)
    pak = tmp_path / "glob.pak"
    pack_directory(src, pak, compression="none")

    with FolderVFS(src) as folder, PakVFS(pak) as archive:
        for directory, pattern in (
            ("", "*.json"),
            ("", "*.png"),
            ("", "**/*.png"),
            ("sprites", "*.png"),
            ("sprites", "**/*.png"),
            ("", "sprites/**/boss.png"),
        ):
            assert archive.glob(directory, pattern) == folder.glob(directory, pattern)

        with pytest.raises(PathTraversalError):
            archive.glob("", "../*.png")
        with pytest.raises(PathTraversalError):
            archive.glob("", "/*.png")


def test_layered_vfs_read_bytes_traversal_not_masked(tmp_path: Path) -> None:
    from plyunit_vfs import FolderVFS, LayeredVFS

    base_dir = tmp_path / "base"
    base_dir.mkdir()
    with LayeredVFS() as vfs:
        vfs.add("base", FolderVFS(base_dir), priority=0)
        with pytest.raises(PathTraversalError):
            vfs.read_bytes("../secret.txt")
        with pytest.raises(PathTraversalError):
            vfs.read_bytes("/etc/passwd")
        with pytest.raises(AssetNotFoundError):
            vfs.read_bytes("missing.txt")


def test_pak_invalid_utf8_path_raises_format_error(tmp_path: Path) -> None:
    import hashlib

    from plyunit_vfs._format import (
        BLOB_RECORD_STRUCT,
        CODEC_NONE,
        ENTRY_FIXED_STRUCT,
        FLAG_TOC_HASH,
        FORMAT_VERSION,
        MAGIC,
        PATH_LEN_STRUCT,
    )

    payload = b"hello"
    content_hash = hashlib.sha256(payload).digest()
    bad_path = b"\xff\xfe.txt"
    blob_bytes = BLOB_RECORD_STRUCT.pack(
        HEADER_STRUCT.size, len(payload), len(payload), CODEC_NONE, 0, content_hash
    )
    entry_bytes = (
        PATH_LEN_STRUCT.pack(len(bad_path)) + bad_path + ENTRY_FIXED_STRUCT.pack(0)
    )
    index_bytes = blob_bytes + entry_bytes
    header = HEADER_STRUCT.pack(
        MAGIC,
        FORMAT_VERSION,
        FLAG_TOC_HASH,
        1,
        1,
        HEADER_STRUCT.size + len(payload),
        len(index_bytes),
        0,
    )
    digest = hashlib.sha256(index_bytes).digest()
    pak = tmp_path / "bad_utf8.pak"
    pak.write_bytes(header + payload + index_bytes + digest)

    with pytest.raises(PakFormatError, match="Invalid UTF-8"):
        PakVFS(pak)


def test_pak_truncated_zlib_stream_raises_integrity_error(tmp_path: Path) -> None:
    import hashlib
    import zlib

    from plyunit_vfs._format import (
        BLOB_RECORD_STRUCT,
        ENTRY_FIXED_STRUCT,
        FLAG_TOC_HASH,
        FORMAT_VERSION,
        MAGIC,
        PATH_LEN_STRUCT,
    )

    raw = b"A" * 200
    content_hash = hashlib.sha256(raw).digest()
    comp = zlib.compress(raw)
    truncated = comp[:-4]
    path_bytes = b"a.txt"
    blob_bytes = BLOB_RECORD_STRUCT.pack(
        HEADER_STRUCT.size,
        len(truncated),
        len(raw),
        CODEC_ZLIB,
        zlib.crc32(raw) & 0xFFFFFFFF,
        content_hash,
    )
    entry_bytes = (
        PATH_LEN_STRUCT.pack(len(path_bytes)) + path_bytes + ENTRY_FIXED_STRUCT.pack(0)
    )
    index_bytes = blob_bytes + entry_bytes
    header = HEADER_STRUCT.pack(
        MAGIC,
        FORMAT_VERSION,
        FLAG_TOC_HASH,
        1,
        1,
        HEADER_STRUCT.size + len(truncated),
        len(index_bytes),
        0,
    )
    digest = hashlib.sha256(index_bytes).digest()
    pak = tmp_path / "trunc_zlib.pak"
    pak.write_bytes(header + truncated + index_bytes + digest)

    with PakVFS(pak, verify_crc=False) as vfs:
        with pytest.raises(PakIntegrityError, match="Truncated zlib"):
            vfs.read_bytes("a.txt")
