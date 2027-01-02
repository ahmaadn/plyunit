"""Binary .pak format definitions, path normalization, and crypto helpers."""

from __future__ import annotations

import hashlib
import os
import struct
from dataclasses import dataclass

from plyunit_vfs.exceptions import PakIntegrityError, PathTraversalError

MAGIC = b"PLYP"
FORMAT_VERSION = 2

CONTENT_HASH_SIZE = 32  # SHA-256 digest
HEADER_STRUCT = struct.Struct("<4sHHIIQQI")  # 36 bytes
BLOB_RECORD_STRUCT = struct.Struct(
    "<QQQBI32s"
)  # offset, stored, raw, codec, crc32, content_hash
ENTRY_FIXED_STRUCT = struct.Struct("<I")  # blob_id
PATH_LEN_STRUCT = struct.Struct("<H")
TOC_DIGEST_SIZE = 32  # SHA-256 / HMAC-SHA256

FLAG_XOR = 1 << 0
FLAG_ZSTD = 1 << 1
FLAG_AES256GCM = 1 << 2
FLAG_TOC_HASH = 1 << 3
KNOWN_FLAGS = FLAG_XOR | FLAG_ZSTD | FLAG_AES256GCM | FLAG_TOC_HASH

CODEC_NONE = 0
CODEC_ZLIB = 1
CODEC_ZSTD = 2

AEAD_NONCE_SIZE = 12
AEAD_TAG_SIZE = 16

DEFAULT_MAX_ENTRY_COUNT = 200_000
DEFAULT_MAX_PATH_LEN = 1024
DEFAULT_MAX_ENTRY_BYTES = 128 * 1024 * 1024

SKIP_COMPRESS_EXTS = frozenset({
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".ogg",
    ".mp3",
    ".flac",
    ".mp4",
    ".zip",
    ".gz",
    ".bz2",
    ".xz",
    ".zst",
})


@dataclass(frozen=True, slots=True)
class PakBlob:
    """Physical payload stored once in a PLYP v2 .pak archive."""

    blob_id: int
    offset: int
    stored_size: int
    raw_size: int
    codec: int
    crc32: int
    content_hash: bytes


@dataclass(frozen=True, slots=True)
class PakEntry:
    """Metadata for a logical entry pointing at a shared blob in a .pak archive."""

    path: str
    blob_id: int
    offset: int
    stored_size: int
    raw_size: int
    codec: int
    crc32: int
    content_hash: bytes


def normalize_vfs_path(path: str, /, *, allow_empty: bool = False) -> str:
    """Normalize a virtual asset path to POSIX form and reject traversal."""
    if "\x00" in path:
        raise PathTraversalError(f"Null byte in path: {path!r}")
    raw = path.replace("\\", "/")
    if raw.startswith("/") or (len(raw) >= 2 and raw[1] == ":"):
        raise PathTraversalError(f"Absolute path forbidden in VFS: {path!r}")
    parts: list[str] = []
    for part in raw.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            raise PathTraversalError(f"Path traversal forbidden: {path!r}")
        parts.append(part)
    if not parts and not allow_empty:
        raise PathTraversalError(f"Empty path forbidden: {path!r}")
    return "/".join(parts)


def xor_bytes(data: bytes | memoryview, key: bytes) -> bytes:
    """Fast repeating-key XOR mask/unmask using Python big-int XOR."""
    if not key:
        raise ValueError("XOR key must be non-empty")
    n = len(data)
    if n == 0:
        return b""
    keystream = (key * ((n // len(key)) + 1))[:n]
    d_int = int.from_bytes(data, "little")
    k_int = int.from_bytes(keystream, "little")
    return (d_int ^ k_int).to_bytes(n, "little")


def derive_aes_key(key: bytes) -> bytes:
    """Derive a 32-byte AES-256 key from arbitrary key bytes."""
    if not key:
        raise ValueError("Encryption key must be non-empty")
    return hashlib.sha256(key).digest()


def encrypt_aes256gcm(plaintext: bytes, key: bytes, aad: bytes) -> bytes:
    """Encrypt bytes with AES-256-GCM (returns nonce || ciphertext || tag)."""
    try:
        from cryptography.hazmat.primitives.ciphers.aead import (  # pyrefly: ignore [missing-import]
            AESGCM,
        )
    except ImportError as exc:
        raise RuntimeError(
            "AES-256-GCM requires optional dependency 'cryptography' "
            "(install plyunit-vfs[crypto])."
        ) from exc
    nonce = os.urandom(AEAD_NONCE_SIZE)
    cipher = AESGCM(derive_aes_key(key))
    return nonce + cipher.encrypt(nonce, plaintext, aad)


def decrypt_aes256gcm(blob: bytes | memoryview, key: bytes, aad: bytes) -> bytes:
    """Decrypt AES-256-GCM blob produced by encrypt_aes256gcm."""
    try:
        from cryptography.hazmat.primitives.ciphers.aead import (  # pyrefly: ignore [missing-import]
            AESGCM,
        )
    except ImportError as exc:
        raise RuntimeError(
            "AES-256-GCM requires optional dependency 'cryptography' "
            "(install plyunit-vfs[crypto])."
        ) from exc
    if len(blob) < AEAD_NONCE_SIZE + AEAD_TAG_SIZE:
        raise PakIntegrityError("Truncated AES-256-GCM payload")
    raw = bytes(blob)
    nonce = raw[:AEAD_NONCE_SIZE]
    ciphertext = raw[AEAD_NONCE_SIZE:]
    cipher = AESGCM(derive_aes_key(key))
    try:
        return cipher.decrypt(nonce, ciphertext, aad)
    except Exception as exc:
        raise PakIntegrityError("AES-256-GCM authentication failed") from exc
