"""Strict vfs:// and uid:// URI parsing, asset_id validation, and UID helpers."""

from __future__ import annotations

import hashlib
import re
import secrets
from collections.abc import Set as AbstractSet
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Literal

from plyunit.utils.exceptions import InvalidAssetIDError, InvalidAssetURIError

__all__ = (
    "ASSET_SCHEME",
    "BASE36_ALPHABET",
    "UID_SCHEME",
    "AssetURI",
    "bare_uid",
    "compute_content_hash",
    "default_asset_id_from_path",
    "format_uid",
    "generate_uid",
    "int_to_base36",
    "is_asset_uri",
    "normalize_rel_posix_path",
    "parse_asset_uri",
    "uid_to_int",
    "validate_asset_id",
    "validate_bare_uid",
)

ASSET_SCHEME = "vfs://"
UID_SCHEME = "uid://"
BASE36_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyz"
_MAX_UINT64 = (1 << 64) - 1
_ASSET_ID_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_UID_BARE_RE = re.compile(r"^[0-9a-z]{1,13}$")


@dataclass(frozen=True, slots=True)
class AssetURI:
    """Parsed canonical asset URI (``vfs://path[#sub]`` or ``uid://b36[#sub]``)."""

    scheme: Literal["vfs", "uid"]
    path: str
    sub_asset: str | None = None


def is_asset_uri(value: str) -> bool:
    """Return True if ``value`` starts with ``vfs://`` or ``uid://``."""
    return isinstance(value, str) and (
        value.startswith(ASSET_SCHEME) or value.startswith(UID_SCHEME)
    )


def int_to_base36(value: int) -> str:
    """Encode a non-negative 64-bit integer as lowercase Base36."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise InvalidAssetURIError(f"UID integer must be >= 0, got {value!r}")
    if value > _MAX_UINT64:
        raise InvalidAssetURIError(f"UID integer exceeds uint64 range: {value}")
    if value == 0:
        return "0"
    chars: list[str] = []
    n = value
    while n > 0:
        n, rem = divmod(n, 36)
        chars.append(BASE36_ALPHABET[rem])
    return "".join(reversed(chars))


def validate_bare_uid(bare: str) -> str:
    """Validate a bare Base36 uint64 UID string (without ``uid://`` prefix)."""
    if not isinstance(bare, str) or not _UID_BARE_RE.fullmatch(bare):
        raise InvalidAssetURIError(f"Invalid UID format: {bare!r}")
    if len(bare) > 1 and bare.startswith("0"):
        raise InvalidAssetURIError(f"UID must not have leading zeros: {bare!r}")
    value = int(bare, 36)
    if value > _MAX_UINT64:
        raise InvalidAssetURIError(f"UID exceeds uint64 range: {bare!r}")
    return bare


def uid_to_int(uid: str) -> int:
    """Parse ``uid://<base36>`` (or bare Base36) into an unsigned 64-bit integer."""
    return int(bare_uid(uid), 36)


def bare_uid(uid: str) -> str:
    """Return the validated bare Base36 identifier (stripping ``uid://`` if present)."""
    if not isinstance(uid, str):
        raise InvalidAssetURIError(f"UID must be a string, got {type(uid).__name__}")
    raw = uid[len(UID_SCHEME) :] if uid.startswith(UID_SCHEME) else uid
    return validate_bare_uid(raw)


def format_uid(uid: str) -> str:
    """Return the canonical ``uid://<base36>`` form."""
    return f"{UID_SCHEME}{bare_uid(uid)}"


def generate_uid(existing: AbstractSet[str] = frozenset()) -> str:
    """Generate a random unsigned 64-bit Base36 bare UID not in ``existing``."""
    while True:
        candidate = int_to_base36(secrets.randbits(64))
        if candidate not in existing:
            return candidate


def normalize_rel_posix_path(path: str) -> str:
    """Validate and return a clean relative POSIX file path inside the VFS root.

    Rejects empty paths, null bytes, backslashes, leading slashes, Windows drive
    prefixes, traversal segments (``..``), ``.``, empty segments (``//``), and
    control characters.
    """
    if not isinstance(path, str) or not path:
        raise InvalidAssetURIError(f"Asset path must be a non-empty string: {path!r}")
    if "\x00" in path or any(ord(ch) < 32 for ch in path):
        raise InvalidAssetURIError(f"Control character forbidden in path: {path!r}")
    if "\\" in path:
        raise InvalidAssetURIError(f"Backslash forbidden in VFS path: {path!r}")
    if path.startswith("/") or (len(path) >= 2 and path[1] == ":"):
        raise InvalidAssetURIError(f"Absolute path forbidden in VFS path: {path!r}")
    parts = path.split("/")
    for part in parts:
        if part in ("", ".", ".."):
            raise InvalidAssetURIError(f"Invalid path segment {part!r} in {path!r}")
    return "/".join(parts)


def _split_fragment(raw: str, label: str) -> tuple[str, str | None]:
    if "#" not in raw:
        return raw, None
    parts = raw.split("#")
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise InvalidAssetURIError(
            f"Invalid '#' sub-asset fragment in {label}: {raw!r}"
        )
    return parts[0], parts[1]


def parse_asset_uri(raw: str) -> AssetURI:
    """Parse a strict ``vfs://path[#sub]`` or ``uid://base36[#sub]`` URI."""
    if not isinstance(raw, str) or not raw:
        raise InvalidAssetURIError(f"Asset URI must be a non-empty string: {raw!r}")
    if any(ch.isspace() for ch in raw):
        raise InvalidAssetURIError(f"Whitespace forbidden in asset URI: {raw!r}")

    if raw.startswith(ASSET_SCHEME):
        body = raw[len(ASSET_SCHEME) :]
        path_part, sub = _split_fragment(body, "URI")
        if "://" in path_part:
            raise InvalidAssetURIError(f"Nested scheme forbidden in URI: {raw!r}")
        norm = normalize_rel_posix_path(path_part)
        if sub is not None:
            validate_asset_id(sub, allow_fragment=False)
        return AssetURI(scheme="vfs", path=norm, sub_asset=sub)

    if raw.startswith(UID_SCHEME):
        body = raw[len(UID_SCHEME) :]
        uid_part, sub = _split_fragment(body, "URI")
        validated_uid = validate_bare_uid(uid_part)
        if sub is not None:
            validate_asset_id(sub, allow_fragment=False)
        return AssetURI(scheme="uid", path=validated_uid, sub_asset=sub)

    raise InvalidAssetURIError(
        f"Asset URI must start with '{ASSET_SCHEME}' or '{UID_SCHEME}': {raw!r}"
    )


def validate_asset_id(
    asset_id: str,
    /,
    *,
    allow_fragment: bool = False,
) -> tuple[str, str | None]:
    """Validate canonical POSIX ``asset_id`` grammar and optionally split ``#sub``.

    Segments separated by ``/`` must match ``[A-Za-z0-9_.-]+`` and cannot be
    ``.`` or ``..``. Backslashes, whitespace, schemes (``://``), leading or
    trailing slashes, and empty segments are rejected.
    """
    if not isinstance(asset_id, str) or not asset_id:
        raise InvalidAssetIDError(f"asset_id must be a non-empty string: {asset_id!r}")
    if "://" in asset_id:
        raise InvalidAssetIDError(
            f"asset_id must not include a URI scheme: {asset_id!r}"
        )
    if "\\" in asset_id:
        raise InvalidAssetIDError(f"Backslash forbidden in asset_id: {asset_id!r}")
    if any(ch.isspace() or ord(ch) < 32 for ch in asset_id):
        raise InvalidAssetIDError(
            f"Whitespace or control chars forbidden in asset_id: {asset_id!r}"
        )

    sub: str | None = None
    root = asset_id
    if "#" in asset_id:
        if not allow_fragment:
            raise InvalidAssetIDError(
                f"Fragment '#' is reserved for sub-assets in asset_id: {asset_id!r}"
            )
        pieces = asset_id.split("#")
        if len(pieces) != 2 or not pieces[0] or not pieces[1]:
            raise InvalidAssetIDError(
                f"Invalid '#' sub-asset fragment in asset_id: {asset_id!r}"
            )
        root, sub = pieces

    for segment in root.split("/"):
        if segment in ("", ".", "..") or not _ASSET_ID_SEGMENT_RE.fullmatch(segment):
            raise InvalidAssetIDError(
                f"Invalid segment {segment!r} in asset_id: {asset_id!r}"
            )

    if sub is not None:
        for segment in sub.split("/"):
            if segment in ("", ".", "..") or not _ASSET_ID_SEGMENT_RE.fullmatch(
                segment
            ):
                raise InvalidAssetIDError(
                    f"Invalid sub-asset segment {segment!r} in asset_id: {asset_id!r}"
                )

    return root, sub


def default_asset_id_from_path(rel_posix_path: str) -> str:
    """Derive default ``asset_id`` from a relative POSIX path (no prefix, no ext)."""
    norm = normalize_rel_posix_path(rel_posix_path)
    stem_path = PurePosixPath(norm).with_suffix("")
    asset_id = stem_path.as_posix()
    root, _ = validate_asset_id(asset_id, allow_fragment=False)
    return root


def compute_content_hash(data: bytes | memoryview) -> str:
    """Compute lowercase SHA-256 hex digest of raw asset bytes in memory."""
    return hashlib.sha256(data).hexdigest()
