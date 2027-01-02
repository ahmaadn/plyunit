"""Standalone .meta.json validation, sync, prune, and audit for plyunit-build."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from plyunit_vfs._format import normalize_vfs_path

from plyunit_build.exceptions import BuildError

META_FILENAME = ".meta.json"
META_SCHEMA_VERSION = 1
_BASE36_ALPHABET = "0123456789abcdefghijklmnopqrstuvwxyz"
_MAX_UINT64 = (1 << 64) - 1
_UID_RE = re.compile(r"^[0-9a-z]{1,13}$")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_ASSET_ID_SEG_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_SKIP_FILES = frozenset({META_FILENAME, f"{META_FILENAME}.tmp", ".gitkeep"})


@dataclass(frozen=True, slots=True)
class AuditReport:
    """Result returned by ``audit_assets_dir``."""

    entry_count: int
    missing_paths: tuple[str, ...]
    untracked_paths: tuple[str, ...]
    duplicate_hash_groups: tuple[tuple[str, ...], ...]
    dangling_refs: tuple[str, ...]
    errors: tuple[str, ...]


def _int_to_base36(value: int) -> str:
    if value == 0:
        return "0"
    chars: list[str] = []
    n = value
    while n > 0:
        n, rem = divmod(n, 36)
        chars.append(_BASE36_ALPHABET[rem])
    return "".join(reversed(chars))


def _generate_uid(used: set[str]) -> str:
    while True:
        candidate = _int_to_base36(secrets.randbits(64))
        if candidate not in used:
            used.add(candidate)
            return candidate


def _reject_dup_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise BuildError(f"Duplicate JSON key in {META_FILENAME}: {key!r}")
        obj[key] = value
    return obj


def _validate_uid(uid: str) -> None:
    if not isinstance(uid, str) or not _UID_RE.fullmatch(uid):
        raise BuildError(f"Invalid UID in {META_FILENAME}: {uid!r}")
    if len(uid) > 1 and uid.startswith("0"):
        raise BuildError(f"UID must not have leading zeros: {uid!r}")
    if int(uid, 36) > _MAX_UINT64:
        raise BuildError(f"UID exceeds uint64 range: {uid!r}")


def _validate_asset_id(asset_id: str) -> None:
    if (
        not isinstance(asset_id, str)
        or not asset_id
        or "://" in asset_id
        or "#" in asset_id
    ):
        raise BuildError(f"Invalid asset_id in {META_FILENAME}: {asset_id!r}")
    for seg in asset_id.split("/"):
        if seg in ("", ".", "..") or not _ASSET_ID_SEG_RE.fullmatch(seg):
            raise BuildError(f"Invalid asset_id segment {seg!r} in {asset_id!r}")


def load_meta_file(assets_dir: Path) -> dict[str, dict[str, Any]] | None:
    """Load and validate ``<assets_dir>/.meta.json``; return ``None`` if absent."""
    meta_path = assets_dir.resolve() / META_FILENAME
    if not meta_path.is_file():
        return None
    try:
        data = json.loads(
            meta_path.read_text(encoding="utf-8"), object_pairs_hook=_reject_dup_keys
        )
    except BuildError:
        raise
    except json.JSONDecodeError as exc:
        raise BuildError(f"Invalid JSON in {meta_path}: {exc}") from exc

    if not isinstance(data, dict) or data.get("version") != META_SCHEMA_VERSION:
        raise BuildError(
            f"Unsupported or invalid {META_FILENAME} schema in {assets_dir}"
        )
    entries = data.get("entries")
    if not isinstance(entries, dict):
        raise BuildError(f"{META_FILENAME} 'entries' must be an object")

    seen_paths: dict[str, str] = {}
    seen_domain_ids: dict[tuple[str, str], str] = {}
    validated: dict[str, dict[str, Any]] = {}
    for uid, raw_entry in entries.items():
        _validate_uid(uid)
        if not isinstance(raw_entry, dict):
            raise BuildError(f"{META_FILENAME} entry '{uid}' must be an object")
        raw_path = raw_entry.get("path")
        content_hash = raw_entry.get("content_hash")
        if not isinstance(raw_path, str) or not isinstance(content_hash, str):
            raise BuildError(
                f"{META_FILENAME} entry '{uid}' requires string "
                "'path' and 'content_hash'"
            )
        norm = normalize_vfs_path(raw_path)
        if not _SHA256_RE.fullmatch(content_hash):
            raise BuildError(f"Invalid content_hash for UID '{uid}' in {META_FILENAME}")
        folded_path = norm.casefold()
        if folded_path in seen_paths:
            raise BuildError(
                f"Duplicate path '{norm}' in {META_FILENAME} "
                f"(UIDs '{seen_paths[folded_path]}' and '{uid}')"
            )
        seen_paths[folded_path] = uid

        domain = raw_entry.get("domain")
        asset_id = raw_entry.get("asset_id")
        if (domain is None) != (asset_id is None):
            raise BuildError(
                f"{META_FILENAME} entry '{uid}' must set both 'domain' "
                "and 'asset_id', or neither"
            )
        if domain is not None and asset_id is not None:
            if not isinstance(domain, str) or not domain.strip():
                raise BuildError(f"Invalid domain for UID '{uid}': {domain!r}")
            _validate_asset_id(asset_id)
            key = (domain, asset_id.casefold())
            if key in seen_domain_ids:
                raise BuildError(
                    f"Duplicate asset_id '{asset_id}' in domain '{domain}' "
                    f"(UIDs '{seen_domain_ids[key]}' and '{uid}')"
                )
            seen_domain_ids[key] = uid

        validated[uid] = {
            "path": norm,
            "content_hash": content_hash,
            "domain": domain,
            "asset_id": asset_id,
        }
    return validated


def _save_meta_file(assets_dir: Path, entries: dict[str, dict[str, Any]]) -> bool:
    meta_path = assets_dir.resolve() / META_FILENAME
    payload = {
        "version": META_SCHEMA_VERSION,
        "entries": {uid: entries[uid] for uid in sorted(entries)},
    }
    serialized = json.dumps(payload, indent=2) + "\n"
    if meta_path.is_file() and meta_path.read_text(encoding="utf-8") == serialized:
        return False
    tmp_path = assets_dir.resolve() / f"{META_FILENAME}.tmp"
    try:
        tmp_path.write_text(serialized, encoding="utf-8")
        os.replace(tmp_path, meta_path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise
    return True


def _scan_files(assets_dir: Path) -> tuple[dict[str, str], tuple[tuple[str, ...], ...]]:
    root = assets_dir.resolve()
    if not root.is_dir():
        raise BuildError(f"Assets directory not found: {root}")
    hashes: dict[str, str] = {}
    folded_seen: dict[str, str] = {}
    by_hash: defaultdict[str, list[str]] = defaultdict(list)
    for p in sorted(root.rglob("*")):
        if p.is_symlink():
            target = p.resolve()
            if not target.is_relative_to(root):
                raise BuildError(f"Symlink escapes assets directory: {p}")
            if not target.is_file():
                continue
        elif not p.is_file():
            continue
        if p.name in _SKIP_FILES:
            continue
        rel = normalize_vfs_path(p.relative_to(root).as_posix())
        folded = rel.casefold()
        if folded in folded_seen:
            raise BuildError(
                f"Case-conflicting files on disk: '{folded_seen[folded]}' and '{rel}'"
            )
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        hashes[rel] = digest
        folded_seen[folded] = rel
        by_hash[digest].append(rel)
    dup_groups = tuple(tuple(paths) for paths in by_hash.values() if len(paths) > 1)
    return hashes, dup_groups


def _check_ref_exists(ref: str, config_rel: str, known_files: set[str]) -> bool:
    raw = ref[len("vfs://") :] if ref.startswith("vfs://") else ref
    if raw.startswith("uid://"):
        return True
    try:
        norm = normalize_vfs_path(raw)
    except Exception:
        return False
    if norm in known_files:
        return True
    parent = PurePosixPath(config_rel).parent
    if str(parent) != ".":
        try:
            sidecar = normalize_vfs_path((parent / norm).as_posix())
        except Exception:
            return False
        if sidecar in known_files:
            return True
    return False


def find_dangling_refs(
    assets_dir: Path,
    known_files: set[str],
    meta_entries: dict[str, dict[str, Any]] | None,
) -> tuple[str, ...]:
    """Check engine JSON configs in ``assets_dir`` for missing referenced files/UIDs."""
    root = assets_dir.resolve()
    known_uids = set(meta_entries) if meta_entries is not None else set()
    dangling: list[str] = []

    for rel in sorted(known_files):
        if not rel.endswith(".json"):
            continue
        try:
            data = json.loads((root / rel).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError):
            continue
        if not isinstance(data, dict):
            continue

        image_ref = data.get("image_path")
        if isinstance(image_ref, str) and image_ref:
            if image_ref.startswith("uid://"):
                uid = image_ref[len("uid://") :]
                if meta_entries is not None and uid not in known_uids:
                    dangling.append(f"{rel}: missing image_path {image_ref}")
            elif not _check_ref_exists(image_ref, rel, known_files):
                dangling.append(f"{rel}: missing image_path {image_ref}")

        entries = data.get("entries")
        if isinstance(entries, list) and "base_path" in data:
            base_rel = str(data.get("base_path") or ".")
            for item in entries:
                if not isinstance(item, dict):
                    continue
                epath = item.get("path")
                if not isinstance(epath, str) or not epath:
                    continue
                if epath.startswith("uid://"):
                    uid = epath[len("uid://") :]
                    if meta_entries is not None and uid not in known_uids:
                        dangling.append(f"{rel}: missing bank entry {epath}")
                elif epath.startswith("vfs://"):
                    if not _check_ref_exists(epath, rel, known_files):
                        dangling.append(f"{rel}: missing bank entry {epath}")
                else:
                    joined = (
                        (PurePosixPath(base_rel) / epath).as_posix()
                        if base_rel not in ("", ".")
                        else epath
                    )
                    if not _check_ref_exists(joined, rel, known_files):
                        dangling.append(f"{rel}: missing bank entry {epath}")
    return tuple(dangling)


def sync_meta_dir(assets_dir: Path) -> tuple[dict[str, dict[str, Any]], bool, int, int]:
    """Sync ``<assets_dir>/.meta.json``; return entries, wrote, added, relinked."""
    entries = load_meta_file(assets_dir) or {}
    disk_hashes, _ = _scan_files(assets_dir)
    existing_paths = {e["path"]: uid for uid, e in entries.items()}
    missing_by_hash: defaultdict[str, list[str]] = defaultdict(list)

    for uid, entry in sorted(entries.items()):
        digest = disk_hashes.get(entry["path"])
        if digest is not None:
            entry["content_hash"] = digest
        else:
            missing_by_hash[entry["content_hash"]].append(uid)

    new_by_hash: defaultdict[str, list[str]] = defaultdict(list)
    for rel, digest in sorted(disk_hashes.items()):
        if rel not in existing_paths:
            new_by_hash[digest].append(rel)

    relinked_new: set[str] = set()
    relinked_count = 0
    for digest, miss_uids in sorted(missing_by_hash.items()):
        candidates = new_by_hash.get(digest, [])
        if len(miss_uids) == 1 and len(candidates) == 1:
            uid = miss_uids[0]
            entries[uid]["path"] = candidates[0]
            relinked_new.add(candidates[0])
            relinked_count += 1

    used_uids = set(entries)
    added_count = 0
    for rel, digest in sorted(disk_hashes.items()):
        if rel in existing_paths or rel in relinked_new:
            continue
        uid = _generate_uid(used_uids)
        entries[uid] = {
            "path": rel,
            "content_hash": digest,
            "domain": None,
            "asset_id": None,
        }
        added_count += 1

    wrote = _save_meta_file(assets_dir, entries)
    return entries, wrote, added_count, relinked_count


def prune_meta_dir(assets_dir: Path) -> tuple[str, ...]:
    """Delete ``.meta.json`` entries whose files are absent on disk."""
    entries = load_meta_file(assets_dir)
    if entries is None:
        return ()
    disk_hashes, _ = _scan_files(assets_dir)
    removed: list[str] = []
    for uid, entry in list(entries.items()):
        if entry["path"] not in disk_hashes:
            removed.append(entry["path"])
            entries.pop(uid)
    if removed:
        _save_meta_file(assets_dir, entries)
    return tuple(sorted(removed))


def audit_assets_dir(assets_dir: Path) -> AuditReport:
    """Audit ``assets_dir`` and optional ``.meta.json`` without modifying disk."""
    disk_hashes, dup_groups = _scan_files(assets_dir)
    errors: list[str] = []
    entries: dict[str, dict[str, Any]] | None = None
    try:
        entries = load_meta_file(assets_dir)
    except BuildError as exc:
        errors.append(str(exc))

    missing: tuple[str, ...] = ()
    untracked: tuple[str, ...] = ()
    if entries is not None:
        tracked_paths = {e["path"] for e in entries.values()}
        missing = tuple(sorted(tracked_paths - set(disk_hashes)))
        untracked = tuple(sorted(set(disk_hashes) - tracked_paths))

    dangling = find_dangling_refs(assets_dir, set(disk_hashes), entries)
    return AuditReport(
        entry_count=len(disk_hashes),
        missing_paths=missing,
        untracked_paths=untracked,
        duplicate_hash_groups=dup_groups,
        dangling_refs=dangling,
        errors=tuple(errors),
    )
