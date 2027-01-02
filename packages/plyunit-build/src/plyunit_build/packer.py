"""Deterministic PLYP .pak packer and inspector/verifier."""

from __future__ import annotations

import fnmatch
import hashlib
import hmac
import zlib
from dataclasses import dataclass
from pathlib import Path

from plyunit_vfs._format import (
    BLOB_RECORD_STRUCT,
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
from plyunit_build.meta import META_FILENAME, find_dangling_refs, load_meta_file


@dataclass(frozen=True, slots=True)
class PackResult:
    """Summary returned by pack_directory."""

    output_path: Path
    entry_count: int
    raw_bytes: int
    stored_bytes: int
    blob_count: int = 0
    deduped_entries: int = 0
    deduped_bytes: int = 0
    duplicate_groups: tuple[tuple[str, ...], ...] = ()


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
            if rel == META_FILENAME:
                raise BuildError(
                    f"Refusing to exclude '{META_FILENAME}' from .pak archive"
                )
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

    meta_entries = load_meta_file(src)
    known_rel_paths = {rel for rel, _ in files if rel != META_FILENAME}
    if meta_entries is not None:
        missing_meta = sorted(
            entry["path"]
            for entry in meta_entries.values()
            if entry["path"] not in known_rel_paths
        )
        if missing_meta:
            raise BuildError(
                f"{META_FILENAME} references missing file(s): {', '.join(missing_meta)}"
            )
    dangling = find_dangling_refs(src, known_rel_paths, meta_entries)
    if dangling:
        raise BuildError(
            "Dangling asset reference(s) found:\n  - " + "\n  - ".join(dangling)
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

    blob_buf = bytearray()
    entry_buf = bytearray()
    blob_ids_by_key: dict[bytes, int] = {}
    paths_by_hash: dict[bytes, list[str]] = {}
    blob_count = 0
    deduped_entries = 0
    deduped_bytes = 0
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
                content_hash = hashlib.sha256(raw).digest()
                paths_by_hash.setdefault(content_hash, []).append(rel)

                blob_id = blob_ids_by_key.get(content_hash)
                if blob_id is None:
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
                        payload = encrypt_aes256gcm(payload, key, content_hash)

                    f.write(payload)
                    stored_size = len(payload)
                    blob_id = blob_count
                    blob_count += 1
                    blob_ids_by_key[content_hash] = blob_id
                    blob_buf += BLOB_RECORD_STRUCT.pack(
                        offset, stored_size, raw_size, codec, crc, content_hash
                    )
                    offset += stored_size
                else:
                    deduped_entries += 1
                    deduped_bytes += raw_size

                rel_bytes = rel.encode("utf-8")
                entry_buf += PATH_LEN_STRUCT.pack(len(rel_bytes))
                entry_buf += rel_bytes
                entry_buf += ENTRY_FIXED_STRUCT.pack(blob_id)

            if has_zstd:
                flags |= FLAG_ZSTD

            index_bytes = bytes(blob_buf) + bytes(entry_buf)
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
                    blob_count,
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

    duplicate_groups = tuple(
        tuple(paths) for paths in paths_by_hash.values() if len(paths) > 1
    )
    return PackResult(
        output_path=out,
        entry_count=len(files),
        raw_bytes=total_raw,
        stored_bytes=out.stat().st_size,
        blob_count=blob_count,
        deduped_entries=deduped_entries,
        deduped_bytes=deduped_bytes,
        duplicate_groups=duplicate_groups,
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
                data = reader.read_entry(entry.path)
                if hashlib.sha256(data).digest() != entry.content_hash:
                    raise BuildError(f"Content hash mismatch for {entry.path}")
            results.append({
                "path": entry.path,
                "blob_id": entry.blob_id,
                "raw_size": entry.raw_size,
                "stored_size": entry.stored_size,
                "codec": entry.codec,
                "crc32": f"{entry.crc32:#010x}",
                "content_hash": entry.content_hash.hex()[:12],
            })
        return results
