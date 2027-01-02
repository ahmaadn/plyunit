"""Centralized deterministic .meta.json registry for project assets."""

from __future__ import annotations

import json
import logging
import os
import re
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

from plyunit.utils.exceptions import (
    AssetNotFoundError,
    DuplicateAssetError,
    DuplicateUIDError,
    MetaRegistryError,
)
from plyunit.utils.vfs_uri import (
    bare_uid,
    compute_content_hash,
    format_uid,
    generate_uid,
    normalize_rel_posix_path,
    validate_asset_id,
    validate_bare_uid,
)

__all__ = (
    "META_FILENAME",
    "META_SCHEMA_VERSION",
    "MetaEntry",
    "MetaRegistry",
    "MetaSyncReport",
)

logger = logging.getLogger(__name__)

META_FILENAME = ".meta.json"
META_SCHEMA_VERSION = 1
_SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_SKIP_FILENAMES = frozenset({META_FILENAME, f"{META_FILENAME}.tmp", ".gitkeep"})


@dataclass(slots=True)
class MetaEntry:
    """Single tracked file identity record in ``.meta.json``."""

    uid: str
    path: str
    content_hash: str
    domain: str | None = None
    asset_id: str | None = None
    missing: bool = False

    @property
    def uid_uri(self) -> str:
        """Return canonical ``uid://<base36>`` string."""
        return format_uid(self.uid)

    def to_dict(self) -> dict[str, Any]:
        """Serialize entry without volatile runtime flags."""
        return {
            "path": self.path,
            "content_hash": self.content_hash,
            "domain": self.domain,
            "asset_id": self.asset_id,
        }


@dataclass(frozen=True, slots=True)
class MetaSyncReport:
    """Summary of changes detected during ``MetaRegistry.sync_folder``."""

    added: tuple[str, ...]
    relinked: tuple[tuple[str, str, str], ...]  # (uid, old_path, new_path)
    missing: tuple[str, ...]
    duplicate_hash_groups: tuple[tuple[str, ...], ...]
    wrote: bool


def _reject_duplicate_json_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for key, value in pairs:
        if key in obj:
            raise MetaRegistryError(f"Duplicate JSON key in {META_FILENAME}: {key!r}")
        obj[key] = value
    return obj


class MetaRegistry:
    """Single-file ``.meta.json`` registry mapping UIDs to VFS paths and hashes."""

    def __init__(self, entries: dict[str, MetaEntry] | None = None) -> None:
        self._entries: dict[str, MetaEntry] = {}
        self._by_path: dict[str, str] = {}
        self._by_path_folded: dict[str, str] = {}
        self._by_domain_id: dict[tuple[str, str], str] = {}
        self._by_domain_id_folded: dict[tuple[str, str], str] = {}
        if entries:
            for entry in entries.values():
                self._insert_validated(entry)

    @property
    def entries(self) -> MappingProxyType[str, MetaEntry]:
        """Read-only view of all tracked entries keyed by bare Base36 UID."""
        return MappingProxyType(self._entries)

    def _insert_validated(self, entry: MetaEntry) -> None:
        uid = validate_bare_uid(entry.uid)
        norm_path = normalize_rel_posix_path(entry.path)
        if not _SHA256_HEX_RE.fullmatch(entry.content_hash):
            raise MetaRegistryError(
                f"Invalid content_hash for UID '{uid}': {entry.content_hash!r}"
            )
        if entry.domain is not None and (
            not isinstance(entry.domain, str) or not entry.domain.strip()
        ):
            raise MetaRegistryError(f"Invalid domain for UID '{uid}': {entry.domain!r}")
        if entry.asset_id is not None:
            validate_asset_id(entry.asset_id, allow_fragment=False)
        if (entry.domain is None) != (entry.asset_id is None):
            raise MetaRegistryError(
                f"Entry '{uid}' must set both 'domain' and 'asset_id', or neither"
            )
        if uid in self._entries:
            raise DuplicateUIDError(
                f"Duplicate UID '{uid}' between "
                f"'{self._entries[uid].path}' and '{norm_path}'"
            )
        folded_path = norm_path.casefold()
        existing_uid = self._by_path_folded.get(folded_path)
        if existing_uid is not None:
            raise MetaRegistryError(
                f"Duplicate or case-conflicting path '{norm_path}' "
                f"(UIDs '{existing_uid}' and '{uid}')"
            )
        if entry.domain is not None and entry.asset_id is not None:
            folded_key = (entry.domain, entry.asset_id.casefold())
            conflict_uid = self._by_domain_id_folded.get(folded_key)
            if conflict_uid is not None:
                existing_id = self._entries[conflict_uid].asset_id
                raise DuplicateAssetError(
                    entry.domain,
                    entry.asset_id,
                    existing_id=existing_id,
                    detail=f"in {META_FILENAME} (UIDs '{conflict_uid}' and '{uid}')",
                )

        normalized = MetaEntry(
            uid=uid,
            path=norm_path,
            content_hash=entry.content_hash,
            domain=entry.domain,
            asset_id=entry.asset_id,
            missing=entry.missing,
        )
        self._entries[uid] = normalized
        self._by_path[norm_path] = uid
        self._by_path_folded[folded_path] = uid
        if normalized.domain is not None and normalized.asset_id is not None:
            self._by_domain_id[(normalized.domain, normalized.asset_id)] = uid
            self._by_domain_id_folded[
                (normalized.domain, normalized.asset_id.casefold())
            ] = uid

    def _rebuild_indexes(self) -> None:
        entries = dict(self._entries)
        self._entries.clear()
        self._by_path.clear()
        self._by_path_folded.clear()
        self._by_domain_id.clear()
        self._by_domain_id_folded.clear()
        for uid in sorted(entries):
            self._insert_validated(entries[uid])

    @classmethod
    def from_json_text(cls, text: str) -> MetaRegistry:
        """Parse and validate a ``.meta.json`` document with duplicate-key checks."""
        try:
            data = json.loads(text, object_pairs_hook=_reject_duplicate_json_keys)
        except MetaRegistryError:
            raise
        except json.JSONDecodeError as exc:
            raise MetaRegistryError(f"Invalid JSON in {META_FILENAME}: {exc}") from exc

        if not isinstance(data, dict):
            raise MetaRegistryError(f"{META_FILENAME} root must be a JSON object")
        version = data.get("version")
        if version != META_SCHEMA_VERSION:
            raise MetaRegistryError(
                f"Unsupported {META_FILENAME} version: {version!r} "
                f"(expected {META_SCHEMA_VERSION})"
            )
        raw_entries = data.get("entries")
        if not isinstance(raw_entries, dict):
            raise MetaRegistryError(f"{META_FILENAME} 'entries' must be a JSON object")

        registry = cls()
        for raw_uid, raw_entry in raw_entries.items():
            if not isinstance(raw_entry, dict):
                raise MetaRegistryError(
                    f"{META_FILENAME} entry '{raw_uid}' must be a JSON object"
                )
            path = raw_entry.get("path")
            content_hash = raw_entry.get("content_hash")
            if not isinstance(path, str) or not isinstance(content_hash, str):
                raise MetaRegistryError(
                    f"{META_FILENAME} entry '{raw_uid}' requires string "
                    "'path' and 'content_hash'"
                )
            registry._insert_validated(
                MetaEntry(
                    uid=raw_uid,
                    path=path,
                    content_hash=content_hash,
                    domain=raw_entry.get("domain"),
                    asset_id=raw_entry.get("asset_id"),
                )
            )
        return registry

    @classmethod
    def load_from_folder(cls, root: Path | str) -> MetaRegistry:
        """Load ``<root>/.meta.json`` if present, else return an empty registry."""
        meta_path = Path(root).resolve() / META_FILENAME
        if not meta_path.is_file():
            return cls()
        return cls.from_json_text(meta_path.read_text(encoding="utf-8"))

    def to_json_text(self) -> str:
        """Serialize deterministically (sorted by UID, no volatile timestamps)."""
        payload = {
            "version": META_SCHEMA_VERSION,
            "entries": {
                uid: self._entries[uid].to_dict() for uid in sorted(self._entries)
            },
        }
        return json.dumps(payload, indent=2) + "\n"

    def save(self, root: Path | str) -> bool:
        """Atomically write ``.meta.json`` only if contents differ from disk."""
        root_path = Path(root).resolve()
        meta_path = root_path / META_FILENAME
        serialized = self.to_json_text()
        if meta_path.is_file() and meta_path.read_text(encoding="utf-8") == serialized:
            return False
        tmp_path = root_path / f"{META_FILENAME}.tmp"
        try:
            tmp_path.write_text(serialized, encoding="utf-8")
            os.replace(tmp_path, meta_path)
        except BaseException:
            tmp_path.unlink(missing_ok=True)
            raise
        return True

    def sync_folder(
        self,
        root: Path | str,
        *,
        write: bool = True,
    ) -> MetaSyncReport:
        """Scan a writable dev asset root, updating entries deterministically.

        - New files receive a fresh 64-bit Base36 UID.
        - A missing entry whose ``content_hash`` matches a single unmatched new
          file is relinked to the new path while preserving its ``uid``.
        - Ambiguous hash matches are logged and given new UIDs rather than
          guessing.
        - Missing files log a warning and stay tracked until explicitly pruned.
        """
        root_path = Path(root).resolve()
        if not root_path.is_dir():
            raise MetaRegistryError(f"Asset root directory not found: {root_path}")

        disk_hashes: dict[str, str] = {}
        disk_by_folded: dict[str, str] = {}
        hash_to_disk_paths: defaultdict[str, list[str]] = defaultdict(list)

        for p in sorted(root_path.rglob("*")):
            if p.is_symlink():
                target = p.resolve()
                if not target.is_relative_to(root_path):
                    raise MetaRegistryError(f"Symlink escapes asset root: {p}")
                if not target.is_file():
                    continue
            elif not p.is_file():
                continue
            if p.name in _SKIP_FILENAMES:
                continue
            rel = normalize_rel_posix_path(p.relative_to(root_path).as_posix())
            folded = rel.casefold()
            if folded in disk_by_folded:
                raise MetaRegistryError(
                    f"Case-conflicting files on disk: "
                    f"'{disk_by_folded[folded]}' and '{rel}'"
                )
            digest = compute_content_hash(p.read_bytes())
            disk_hashes[rel] = digest
            disk_by_folded[folded] = rel
            hash_to_disk_paths[digest].append(rel)

        existing_paths = set(self._by_path)
        missing_uids_by_hash: defaultdict[str, list[str]] = defaultdict(list)
        unmatched_missing_uids: list[str] = []

        for uid, entry in sorted(self._entries.items()):
            digest = disk_hashes.get(entry.path)
            if digest is not None:
                entry.content_hash = digest
                entry.missing = False
            else:
                entry.missing = True
                missing_uids_by_hash[entry.content_hash].append(uid)
                unmatched_missing_uids.append(uid)

        new_paths_by_hash: defaultdict[str, list[str]] = defaultdict(list)
        for rel in sorted(disk_hashes):
            if rel not in existing_paths:
                new_paths_by_hash[disk_hashes[rel]].append(rel)

        relinked: list[tuple[str, str, str]] = []
        relinked_uids: set[str] = set()
        relinked_new_paths: set[str] = set()
        for digest, miss_uids in sorted(missing_uids_by_hash.items()):
            candidates = new_paths_by_hash.get(digest, [])
            if len(miss_uids) == 1 and len(candidates) == 1:
                uid = miss_uids[0]
                new_path = candidates[0]
                entry = self._entries[uid]
                old_path = entry.path
                entry.path = new_path
                entry.missing = False
                relinked.append((uid, old_path, new_path))
                relinked_uids.add(uid)
                relinked_new_paths.add(new_path)
                logger.info(
                    "Relinked moved asset UID '%s': %s -> %s", uid, old_path, new_path
                )
            elif miss_uids and candidates:
                logger.warning(
                    "Ambiguous move/duplicate content_hash %s: missing=%s new=%s; "
                    "assigning new UIDs instead of guessing.",
                    digest[:12],
                    [self._entries[u].path for u in miss_uids],
                    candidates,
                )

        added: list[str] = []
        used_uids = set(self._entries)
        for rel in sorted(disk_hashes):
            if rel in existing_paths or rel in relinked_new_paths:
                continue
            uid = generate_uid(used_uids)
            used_uids.add(uid)
            self._entries[uid] = MetaEntry(
                uid=uid,
                path=rel,
                content_hash=disk_hashes[rel],
            )
            added.append(rel)

        still_missing = tuple(
            self._entries[uid].path
            for uid in unmatched_missing_uids
            if uid not in relinked_uids
        )
        for missing_path in still_missing:
            logger.warning(
                "Asset tracked in %s is missing from disk: %s",
                META_FILENAME,
                missing_path,
            )

        duplicate_groups = tuple(
            tuple(paths) for paths in hash_to_disk_paths.values() if len(paths) > 1
        )
        for group in duplicate_groups:
            logger.warning("Duplicate identical asset content detected: %s", group)

        self._rebuild_indexes()
        wrote = self.save(root_path) if write else False
        return MetaSyncReport(
            added=tuple(added),
            relinked=tuple(relinked),
            missing=still_missing,
            duplicate_hash_groups=duplicate_groups,
            wrote=wrote,
        )

    def resolve_uid(self, uid: str) -> MetaEntry:
        """Resolve ``uid://<base36>`` (or bare UID) to its ``MetaEntry``."""
        key = bare_uid(uid)
        entry = self._entries.get(key)
        if entry is None:
            raise AssetNotFoundError(f"Unknown asset UID: {format_uid(key)}")
        return entry

    def lookup_path(self, rel_posix_path: str) -> MetaEntry | None:
        """Return the ``MetaEntry`` for a normalized relative POSIX path, if tracked."""
        norm = normalize_rel_posix_path(rel_posix_path)
        uid = self._by_path.get(norm)
        return self._entries.get(uid) if uid is not None else None

    def lookup_domain_id(self, domain: str, asset_id: str) -> MetaEntry | None:
        """Return the ``MetaEntry`` registered explicitly for ``(domain, asset_id)``."""
        uid = self._by_domain_id.get((domain, asset_id))
        return self._entries.get(uid) if uid is not None else None

    def prune_missing(self) -> tuple[MetaEntry, ...]:
        """Remove entries marked ``missing`` and return them."""
        removed = tuple(
            entry for _, entry in sorted(self._entries.items()) if entry.missing
        )
        for entry in removed:
            self._entries.pop(entry.uid, None)
        if removed:
            self._rebuild_indexes()
        return removed
