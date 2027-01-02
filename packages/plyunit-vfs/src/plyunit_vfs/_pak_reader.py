"""Memory-mapped O(1) reader for custom PLYP binary .pak archives."""

from __future__ import annotations

import hashlib
import hmac
import mmap
import zlib
from pathlib import Path
from typing import BinaryIO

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
    FORMAT_VERSION,
    HEADER_STRUCT,
    KNOWN_FLAGS,
    MAGIC,
    PATH_LEN_STRUCT,
    TOC_DIGEST_SIZE,
    PakBlob,
    PakEntry,
    decrypt_aes256gcm,
    normalize_vfs_path,
    xor_bytes,
)
from plyunit_vfs.exceptions import (
    AssetNotFoundError,
    PakFormatError,
    PakIntegrityError,
)


class PakReader:
    """Read-only mmap-backed reader for PLYP v2 .pak archives."""

    def __init__(
        self,
        pak_path: Path | str,
        /,
        *,
        key: bytes | None = None,
        verify_crc: bool = True,
        verify_toc_hash: bool = True,
        max_entry_bytes: int = DEFAULT_MAX_ENTRY_BYTES,
    ) -> None:
        self.path = Path(pak_path)
        self._key = key
        self._verify_crc = verify_crc
        self._verify_toc_hash = verify_toc_hash
        self._max_entry_bytes = max_entry_bytes
        self._blobs: tuple[PakBlob, ...] = ()
        self._entries: dict[str, PakEntry] = {}
        self._flags = 0
        self._file: BinaryIO | None = None
        self._mm: mmap.mmap | None = None
        self._open()

    def _open(self) -> None:
        if not self.path.is_file():
            raise FileNotFoundError(f"PAK archive not found: {self.path}")
        file_obj = open(self.path, "rb")  # noqa: SIM115 — closed in close()
        try:
            file_size = self.path.stat().st_size
            if file_size < HEADER_STRUCT.size:
                raise PakFormatError("PAK file smaller than header")
            mm = mmap.mmap(file_obj.fileno(), 0, access=mmap.ACCESS_READ)
        except Exception:
            file_obj.close()
            raise

        self._file = file_obj
        self._mm = mm
        try:
            (
                magic,
                version,
                flags,
                blob_count,
                entry_count,
                index_offset,
                index_size,
                _,
            ) = HEADER_STRUCT.unpack_from(mm, 0)
            if magic != MAGIC:
                raise PakFormatError(f"Invalid PAK magic: {magic!r}")
            if version != FORMAT_VERSION:
                raise PakFormatError(f"Unsupported PAK version: {version}")
            if flags & ~KNOWN_FLAGS:
                raise PakFormatError(f"Unknown critical PAK flags: {flags:#x}")
            if blob_count > DEFAULT_MAX_ENTRY_COUNT:
                raise PakFormatError(f"Too many PAK blobs: {blob_count}")
            if entry_count > DEFAULT_MAX_ENTRY_COUNT:
                raise PakFormatError(f"Too many PAK entries: {entry_count}")
            if (flags & FLAG_XOR) and (flags & FLAG_AES256GCM):
                raise PakFormatError("Conflicting encryption flags in PAK header")
            if (flags & (FLAG_XOR | FLAG_AES256GCM)) and not self._key:
                raise PakFormatError("PAK archive is encrypted; key is required")

            has_toc_hash = bool(flags & FLAG_TOC_HASH)
            expected_end = (
                index_offset + index_size + (TOC_DIGEST_SIZE if has_toc_hash else 0)
            )
            if (
                index_offset < HEADER_STRUCT.size
                or expected_end > file_size
                or index_offset > file_size
            ):
                raise PakFormatError("PAK index bounds exceed archive size")

            index_bytes = mm[index_offset : index_offset + index_size]
            if has_toc_hash and self._verify_toc_hash:
                stored_digest = mm[
                    index_offset + index_size : index_offset
                    + index_size
                    + TOC_DIGEST_SIZE
                ]
                if self._key and (flags & FLAG_AES256GCM):
                    actual_digest = hmac.new(
                        self._key, index_bytes, hashlib.sha256
                    ).digest()
                else:
                    actual_digest = hashlib.sha256(index_bytes).digest()
                if not hmac.compare_digest(actual_digest, stored_digest):
                    raise PakIntegrityError("PAK TOC digest verification failed")

            self._flags = flags
            self._parse_index(index_bytes, blob_count, entry_count, index_offset)
        except Exception:
            self.close()
            raise

    def _parse_index(
        self,
        index_bytes: bytes,
        blob_count: int,
        entry_count: int,
        index_offset: int,
    ) -> None:
        pos = 0
        total = len(index_bytes)
        blobs: list[PakBlob] = []
        for blob_id in range(blob_count):
            if pos + BLOB_RECORD_STRUCT.size > total:
                raise PakFormatError("Truncated PAK index (blob record)")
            offset, stored_size, raw_size, codec, crc32, content_hash = (
                BLOB_RECORD_STRUCT.unpack_from(index_bytes, pos)
            )
            pos += BLOB_RECORD_STRUCT.size
            if offset < HEADER_STRUCT.size or offset + stored_size > index_offset:
                raise PakFormatError(f"Out-of-bounds payload for blob {blob_id}")
            if raw_size > self._max_entry_bytes:
                raise PakIntegrityError(
                    f"Blob {blob_id} exceeds max allowed size ({raw_size} > "
                    f"{self._max_entry_bytes})"
                )
            if codec not in (CODEC_NONE, CODEC_ZLIB, CODEC_ZSTD):
                raise PakFormatError(f"Unsupported codec {codec} for blob {blob_id}")
            blobs.append(
                PakBlob(
                    blob_id=blob_id,
                    offset=offset,
                    stored_size=stored_size,
                    raw_size=raw_size,
                    codec=codec,
                    crc32=crc32,
                    content_hash=content_hash,
                )
            )

        entries: dict[str, PakEntry] = {}
        for _ in range(entry_count):
            if pos + PATH_LEN_STRUCT.size > total:
                raise PakFormatError("Truncated PAK index (path length)")
            (path_len,) = PATH_LEN_STRUCT.unpack_from(index_bytes, pos)
            pos += PATH_LEN_STRUCT.size
            if path_len == 0 or path_len > DEFAULT_MAX_PATH_LEN:
                raise PakFormatError(f"Invalid entry path length: {path_len}")
            if pos + path_len + ENTRY_FIXED_STRUCT.size > total:
                raise PakFormatError("Truncated PAK index (entry record)")
            try:
                raw_path = index_bytes[pos : pos + path_len].decode("utf-8")
            except UnicodeDecodeError as exc:
                raise PakFormatError(f"Invalid UTF-8 in PAK entry path: {exc}") from exc
            pos += path_len
            norm = normalize_vfs_path(raw_path)
            if norm in entries:
                raise PakFormatError(f"Duplicate PAK entry path: {norm}")
            (blob_id,) = ENTRY_FIXED_STRUCT.unpack_from(index_bytes, pos)
            pos += ENTRY_FIXED_STRUCT.size
            if blob_id >= blob_count:
                raise PakFormatError(f"Invalid blob_id {blob_id} for entry: {norm}")
            blob = blobs[blob_id]
            entries[norm] = PakEntry(
                path=norm,
                blob_id=blob_id,
                offset=blob.offset,
                stored_size=blob.stored_size,
                raw_size=blob.raw_size,
                codec=blob.codec,
                crc32=blob.crc32,
                content_hash=blob.content_hash,
            )
        if pos != total:
            raise PakFormatError("Trailing unexpected bytes in PAK index")
        self._blobs = tuple(blobs)
        self._entries = entries

    @property
    def flags(self) -> int:
        return self._flags

    @property
    def blobs(self) -> tuple[PakBlob, ...]:
        return self._blobs

    @property
    def entries(self) -> dict[str, PakEntry]:
        return self._entries

    def entry_meta(self, path: str) -> PakEntry:
        """Return entry metadata (including content hash) without reading payload."""
        norm = normalize_vfs_path(path)
        entry = self._entries.get(norm)
        if entry is None:
            raise AssetNotFoundError(f"Asset not found in PAK: {norm}")
        return entry

    def __len__(self) -> int:
        return len(self._entries)

    def __contains__(self, path: str) -> bool:
        try:
            norm = normalize_vfs_path(path)
        except ValueError:
            return False
        return norm in self._entries

    def read_entry(self, path: str) -> bytes:
        """Read, decrypt, decompress (bounded), and verify a single entry."""
        if self._mm is None:
            raise RuntimeError("PakReader is closed")
        norm = normalize_vfs_path(path)
        entry = self._entries.get(norm)
        if entry is None:
            raise AssetNotFoundError(f"Asset not found in PAK: {norm}")

        payload: bytes | memoryview = memoryview(self._mm)[
            entry.offset : entry.offset + entry.stored_size
        ]
        try:
            if self._flags & FLAG_AES256GCM:
                assert self._key is not None
                payload = decrypt_aes256gcm(payload, self._key, entry.content_hash)
            elif self._flags & FLAG_XOR:
                assert self._key is not None
                payload = xor_bytes(payload, self._key)

            data = self._decompress(payload, entry)
        finally:
            if isinstance(payload, memoryview):
                payload.release()

        if len(data) != entry.raw_size:
            raise PakIntegrityError(
                f"Size mismatch for {norm}: got {len(data)}, expected {entry.raw_size}"
            )
        if self._verify_crc:
            actual_crc = zlib.crc32(data) & 0xFFFFFFFF
            if actual_crc != entry.crc32:
                raise PakIntegrityError(
                    f"CRC32 mismatch for {norm}: "
                    f"got {actual_crc:#010x}, expected {entry.crc32:#010x}"
                )
        return data

    def _decompress(self, payload: bytes | memoryview, entry: PakEntry) -> bytes:
        if entry.codec == CODEC_NONE:
            return bytes(payload)
        if entry.codec == CODEC_ZLIB:
            decomp = zlib.decompressobj()
            out = decomp.decompress(payload, max_length=entry.raw_size + 1)
            if decomp.unconsumed_tail or len(out) > entry.raw_size:
                raise PakIntegrityError(f"Decompression bomb detected for {entry.path}")
            if not decomp.eof:
                raise PakIntegrityError(f"Truncated zlib stream for {entry.path}")
            return out
        if entry.codec == CODEC_ZSTD:
            try:
                import zstandard as zstd  # pyrefly: ignore [missing-import]
            except ImportError as exc:
                raise RuntimeError(
                    "Entry uses zstd compression; install plyunit-vfs[zstd]."
                ) from exc
            dctx = zstd.ZstdDecompressor()
            try:
                return dctx.decompress(bytes(payload), max_output_size=entry.raw_size)
            except Exception as exc:
                raise PakIntegrityError(
                    f"Zstd decompression failed for {entry.path}"
                ) from exc
        raise PakFormatError(f"Unsupported codec {entry.codec} for {entry.path}")

    def close(self) -> None:
        if self._mm is not None:
            self._mm.close()
            self._mm = None
        if self._file is not None:
            self._file.close()
            self._file = None

    def __enter__(self) -> PakReader:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()
