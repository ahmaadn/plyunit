"""Deterministic PLYP .pak packer and inspector/verifier."""

from __future__ import annotations

import fnmatch
import hashlib
import hmac
import zlib
from dataclasses import dataclass
from pathlib import Path

from plyunit_vfs._format import (
    CODEC_NONE,
    CODEC_ZLIB,
    CODEC_ZSTD,
    DEFAULT_MAX_ENTRY_BYTES,
    DEFAULT_MAX_ENTRY_COUNT,
    DEFAULT_MAX_PATH_LEN,
    ENTRY_FIXED_STRUCT,
    FLAG_AES256GCM,
    FLAG_TOC_HASH,
    FLAG_XOR,
    FLAG_ZSTD,
    FORMAT_VERSION,
    HEADER_STRUCT,
    MAGIC,
    PATH_LEN_STRUCT,
    SKIP_COMPRESS_EXTS,
    encrypt_aes256gcm,
    normalize_vfs_path,
    xor_bytes,
)
from plyunit_vfs._pak_reader import PakReader

from plyunit_build.exceptions import BuildError


@dataclass(frozen=True, slots=True)
class PackResult:
    """Summary returned by pack_directory."""

    output_path: Path
    entry_count: int
    raw_bytes: int
    stored_bytes: int


def _is_excluded(rel_posix: str, patterns: tuple[str, ...]) -> bool:
    name = rel_posix.rsplit("/", 1)[-1]
    return any(
        fnmatch.fnmatch(rel_posix, pat) or fnmatch.fnmatch(name, pat)
        for pat in patterns
    )


def _compress(raw: bytes, ext: str, compression: str, level: int) -> tuple[bytes, int]:
    if compression == "none" or ext in SKIP_COMPRESS_EXTS or not raw:
        return raw, CODEC_NONE
    if compression == "zlib":
        comp = zlib.compress(raw, level)
        if len(comp) < len(raw):
            return comp, CODEC_ZLIB
        return raw, CODEC_NONE
    if compression == "zstd":
        try:
            import zstandard as zstd  # pyrefly: ignore [missing-import]
        except ImportError as exc:
            raise BuildError(
                "zstd compression requires optional dependency 'zstandard' "
                "(install plyunit-build[zstd])."
            ) from exc
        comp = zstd.ZstdCompressor(level=level).compress(raw)
        if len(comp) < len(raw):
            return comp, CODEC_ZSTD
        return raw, CODEC_NONE
    raise BuildError(f"Unsupported compression codec: {compression!r}")


def pack_directory(
    source_dir: Path | str,
    output_path: Path | str,
    /,
    *,
    compression: str = "zlib",
    compression_level: int = 6,
    encryption: str = "none",
    key: bytes | None = None,
    verify_toc_hash: bool = True,
    exclude: list[str] | tuple[str, ...] = (),
    max_entry_bytes: int = DEFAULT_MAX_ENTRY_BYTES,
) -> PackResult:
    """Pack a directory tree into a deterministic PLYP .pak archive."""
    src = Path(source_dir).resolve()
    out = Path(output_path).resolve()
    if not src.is_dir():
        raise BuildError(f"Source directory not found: {src}")
    if encryption in ("xor", "aes256gcm") and not key:
        raise BuildError(
            f"Encryption mode {encryption!r} requires a key "
            "(set PLYUNIT_PAK_KEY or pass --key-file)."
        )

    patterns = tuple(exclude)
    files: list[tuple[str, Path]] = []
    seen: set[str] = set()
    for p in sorted(src.rglob("*")):
        if p.is_symlink():
            target = p.resolve()
            if not target.is_relative_to(src):
                raise BuildError(f"Symlink escapes assets directory: {p}")
            if not target.is_file():
                continue
        elif not p.is_file():
            continue
        if p.name == ".gitkeep":
            continue
        rel = normalize_vfs_path(p.relative_to(src).as_posix())
        if _is_excluded(rel, patterns):
            continue
        if rel in seen:
            raise BuildError(f"Duplicate normalized asset path: {rel}")
        rel_bytes_len = len(rel.encode("utf-8"))
        if rel_bytes_len > DEFAULT_MAX_PATH_LEN:
            raise BuildError(
                f"Asset path exceeds max length "
                f"({rel_bytes_len} > {DEFAULT_MAX_PATH_LEN}): {rel}"
            )
        seen.add(rel)
        files.append((rel, p))
        if len(files) > DEFAULT_MAX_ENTRY_COUNT:
            raise BuildError(
                f"Too many assets ({len(files)} > {DEFAULT_MAX_ENTRY_COUNT})"
            )

    flags = 0
    if encryption == "xor":
        flags |= FLAG_XOR
    elif encryption == "aes256gcm":
        flags |= FLAG_AES256GCM
    if verify_toc_hash:
        flags |= FLAG_TOC_HASH

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp_out = out.with_suffix(out.suffix + ".tmp")

    index_buf = bytearray()
    total_raw = 0
    offset = HEADER_STRUCT.size
    has_zstd = False

    try:
        with open(tmp_out, "wb") as f:
            f.write(b"\x00" * HEADER_STRUCT.size)
            for rel, file_path in files:
                stat_size = file_path.stat().st_size
                if stat_size > max_entry_bytes:
                    raise BuildError(
                        f"Asset exceeds max_entry_size "
                        f"({stat_size} > {max_entry_bytes}): {rel}"
                    )
                raw = file_path.read_bytes()
                raw_size = len(raw)
                if raw_size > max_entry_bytes:
                    raise BuildError(
                        f"Asset exceeds max_entry_size "
                        f"({raw_size} > {max_entry_bytes}): {rel}"
                    )
                total_raw += raw_size
                crc = zlib.crc32(raw) & 0xFFFFFFFF
                payload, codec = _compress(
                    raw, file_path.suffix.lower(), compression, compression_level
                )
                if codec == CODEC_ZSTD:
                    has_zstd = True
                if encryption == "xor":
                    assert key is not None
                    payload = xor_bytes(payload, key)
                elif encryption == "aes256gcm":
                    assert key is not None
                    payload = encrypt_aes256gcm(payload, key, rel.encode("utf-8"))

                f.write(payload)
                stored_size = len(payload)
                rel_bytes = rel.encode("utf-8")
                index_buf += PATH_LEN_STRUCT.pack(len(rel_bytes))
                index_buf += rel_bytes
                index_buf += ENTRY_FIXED_STRUCT.pack(
                    offset, stored_size, raw_size, codec, crc
                )
                offset += stored_size

            if has_zstd:
                flags |= FLAG_ZSTD

            index_bytes = bytes(index_buf)
            index_offset = offset
            f.write(index_bytes)
            if verify_toc_hash:
                if key and encryption == "aes256gcm":
                    digest = hmac.new(key, index_bytes, hashlib.sha256).digest()
                else:
                    digest = hashlib.sha256(index_bytes).digest()
                f.write(digest)

            f.seek(0)
            f.write(
                HEADER_STRUCT.pack(
                    MAGIC,
                    FORMAT_VERSION,
                    flags,
                    len(files),
                    index_offset,
                    len(index_bytes),
                    0,
                )
            )

        tmp_out.replace(out)
    except BaseException:
        tmp_out.unlink(missing_ok=True)
        raise
    return PackResult(
        output_path=out,
        entry_count=len(files),
        raw_bytes=total_raw,
        stored_bytes=out.stat().st_size,
    )


def inspect_pak(
    pak_path: Path | str,
    /,
    *,
    key: bytes | None = None,
    verify: bool = False,
) -> list[dict[str, object]]:
    """Return metadata for every entry in a .pak archive (optionally verifying)."""
    with PakReader(
        pak_path, key=key, verify_crc=verify, verify_toc_hash=verify
    ) as reader:
        results: list[dict[str, object]] = []
        for entry in reader.entries.values():
            if verify:
                reader.read_entry(entry.path)
            results.append({
                "path": entry.path,
                "raw_size": entry.raw_size,
                "stored_size": entry.stored_size,
                "codec": entry.codec,
                "crc32": f"{entry.crc32:#010x}",
            })
        return results
