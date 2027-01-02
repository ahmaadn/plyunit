"""Per-domain runtime resource store with dedup, refcounting, and fragments."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Protocol

from plyunit.utils.exceptions import AssetNotFoundError, DuplicateAssetError
from plyunit.utils.vfs_uri import validate_asset_id

__all__ = ("DedupKey", "ResourceHandleProtocol", "ResourceStore")

type DedupKey = tuple[str, tuple[tuple[str, Any], ...]]


class ResourceHandleProtocol(Protocol):
    """Uniform thin contract implemented by all per-type resource handles."""

    @property
    def asset_id(self) -> str: ...
    @property
    def uid(self) -> str | None: ...
    @property
    def generation(self) -> int: ...
    @property
    def is_valid(self) -> bool: ...


@dataclass(slots=True)
class _ResourceSlot[R]:
    slot_id: str
    resource: R
    dedup_key: DedupKey | None
    refcount: int
    generation: int
    primary_path: str | None


class ResourceStore[R, H]:
    """Per-domain runtime resource store enforcing strict IDs, dedup, and refcounting.

    - Root aliases (``asset_id``) live separately from ``(root_id, sub_id)``
      sub-assets so a root registration can never overwrite or detach a region.
    - Case-only collisions (e.g. ``Sprites/Hero`` vs ``sprites/hero``) fail fast
      for Windows/POSIX portability.
    - Two aliases with identical ``dedup_key`` share one underlying resource
      slot; ``dispose`` runs only when the slot's ``refcount`` drops to zero.
    """

    def __init__(self, domain: str) -> None:
        self.domain = domain
        self._aliases: dict[str, str] = {}
        self._aliases_folded: dict[str, str] = {}
        self._alias_uids: dict[str, str | None] = {}
        self._alias_handles: dict[str, H] = {}
        self._sub_assets: dict[tuple[str, str], H] = {}
        self._root_subs: dict[str, set[str]] = {}
        self._slots: dict[str, _ResourceSlot[R]] = {}
        self._dedup_index: dict[DedupKey, str] = {}
        self._next_slot_seq = 1
        self._generation_seq = 1

    def _check_alias_available(self, asset_id: str, *, replace: bool) -> None:
        existing_slot = self._aliases.get(asset_id)
        if existing_slot is not None:
            if not replace:
                raise DuplicateAssetError(self.domain, asset_id)
            return
        folded = asset_id.casefold()
        other = self._aliases_folded.get(folded)
        if other is not None and other != asset_id:
            raise DuplicateAssetError(self.domain, asset_id, existing_id=other)

    def _next_slot_id(self) -> str:
        sid = f"{self.domain}:{self._next_slot_seq}"
        self._next_slot_seq += 1
        return sid

    def _next_generation(self) -> int:
        gen = self._generation_seq
        self._generation_seq += 1
        return gen

    def _decrement_slot(
        self,
        slot_id: str,
        *,
        dispose: Callable[[R], None],
    ) -> None:
        slot = self._slots.get(slot_id)
        if slot is None:
            return
        if slot.refcount <= 1:
            dispose(slot.resource)
            self._slots.pop(slot_id, None)
            if slot.dedup_key is not None:
                mapped = self._dedup_index.get(slot.dedup_key)
                if mapped == slot_id:
                    self._dedup_index.pop(slot.dedup_key, None)
            slot.refcount = 0
            return
        slot.refcount -= 1

    @property
    def aliases(self) -> MappingProxyType[str, H]:
        """Read-only view of registered root handles keyed by ``asset_id``."""
        return MappingProxyType(self._alias_handles)

    @property
    def sub_assets(self) -> MappingProxyType[tuple[str, str], H]:
        """Read-only view of registered sub-asset handles keyed by ``(root, sub)``."""
        return MappingProxyType(self._sub_assets)

    @property
    def slot_count(self) -> int:
        """Number of live underlying resource slots currently held."""
        return len(self._slots)

    def alias_refcount(self, asset_id: str) -> int:
        """Return active refcount for ``asset_id``'s underlying slot, or 0 if absent."""
        slot_id = self._aliases.get(asset_id)
        if slot_id is None:
            return 0
        slot = self._slots.get(slot_id)
        return slot.refcount if slot is not None else 0

    def has(self, asset_id: str) -> bool:
        """Return True if ``asset_id`` (or ``root#sub``) is registered."""
        try:
            root, sub = validate_asset_id(asset_id, allow_fragment=True)
        except ValueError:
            return False
        if sub is not None:
            return (root, sub) in self._sub_assets
        return root in self._aliases

    def register(
        self,
        asset_id: str,
        /,
        *,
        dedup_key: DedupKey | None,
        uid: str | None,
        primary_path: str | None = None,
        factory: Callable[[], R],
        make_handle: Callable[[str, str | None, int, R], H],
        dispose: Callable[[R], None],
        replace: bool = False,
    ) -> H:
        """Register or replace ``asset_id``, deduping when ``dedup_key`` matches."""
        root, sub = validate_asset_id(asset_id, allow_fragment=False)
        assert sub is None
        self._check_alias_available(root, replace=replace)

        old_slot_id = self._aliases.get(root)
        reused_slot_id = (
            self._dedup_index.get(dedup_key) if dedup_key is not None else None
        )
        created_new_slot = False
        reused_same_slot = False
        if reused_slot_id is not None and reused_slot_id in self._slots:
            slot = self._slots[reused_slot_id]
            if old_slot_id == reused_slot_id:
                reused_same_slot = True
                handle = make_handle(root, uid, slot.generation, slot.resource)
                self._alias_uids[root] = uid
                self._alias_handles[root] = handle
                return handle
            slot.refcount += 1
            slot_id = reused_slot_id
            handle = make_handle(root, uid, slot.generation, slot.resource)
        else:
            resource = factory()
            slot_id = self._next_slot_id()
            generation = self._next_generation()
            slot = _ResourceSlot(
                slot_id=slot_id,
                resource=resource,
                dedup_key=dedup_key,
                refcount=1,
                generation=generation,
                primary_path=primary_path,
            )
            try:
                handle = make_handle(root, uid, generation, resource)
            except BaseException:
                dispose(resource)
                raise
            self._slots[slot_id] = slot
            if dedup_key is not None:
                self._dedup_index[dedup_key] = slot_id
            created_new_slot = True

        if old_slot_id is not None and not reused_same_slot:
            try:
                self._decrement_slot(old_slot_id, dispose=dispose)
            except BaseException:
                if created_new_slot:
                    new_slot = self._slots.pop(slot_id, None)
                    if new_slot is not None:
                        if (
                            new_slot.dedup_key is not None
                            and self._dedup_index.get(new_slot.dedup_key) == slot_id
                        ):
                            self._dedup_index.pop(new_slot.dedup_key, None)
                        dispose(new_slot.resource)
                else:
                    slot.refcount -= 1
                raise
            for old_sub in list(self._root_subs.pop(root, ())):
                self._sub_assets.pop((root, old_sub), None)

        self._aliases[root] = slot_id
        self._aliases_folded[root.casefold()] = root
        self._alias_uids[root] = uid
        self._alias_handles[root] = handle
        return handle

    def register_sub_asset(
        self,
        root_id: str,
        sub_id: str,
        handle: H,
        /,
        *,
        replace: bool = False,
    ) -> H:
        """Register a sub-asset handle strictly under an existing root asset."""
        root, _ = validate_asset_id(root_id, allow_fragment=False)
        sub, _ = validate_asset_id(sub_id, allow_fragment=False)
        if root not in self._aliases:
            raise AssetNotFoundError(
                f"Root asset '{root}' not found in domain '{self.domain}'"
            )
        key = (root, sub)
        if key in self._sub_assets and not replace:
            raise DuplicateAssetError(self.domain, f"{root}#{sub}")
        self._sub_assets[key] = handle
        self._root_subs.setdefault(root, set()).add(sub)
        return handle

    def get_sub_asset_ids(self, root_id: str) -> tuple[str, ...]:
        """Return registered sub-asset IDs for ``root_id`` (bare names)."""
        return tuple(sorted(self._root_subs.get(root_id, ())))

    def get(self, asset_id: str) -> H:
        """Lookup a root or ``root#sub`` handle, raising ``KeyError`` if absent."""
        root, sub = validate_asset_id(asset_id, allow_fragment=True)
        if sub is not None:
            handle = self._sub_assets.get((root, sub))
            if handle is None:
                raise KeyError(
                    f"Asset '{root}#{sub}' not found in domain '{self.domain}'"
                )
            return handle
        handle = self._alias_handles.get(root)
        if handle is None:
            raise KeyError(f"Asset '{root}' not found in domain '{self.domain}'")
        return handle

    def get_or_none(self, asset_id: str) -> H | None:
        """Return the handle for ``asset_id`` (or ``root#sub``), or ``None``."""
        try:
            return self.get(asset_id)
        except KeyError:
            return None

    def get_resource(self, asset_id: str) -> R:
        """Return the underlying resource for root ``asset_id``."""
        root, sub = validate_asset_id(asset_id, allow_fragment=True)
        slot_id = self._aliases.get(root)
        if slot_id is None or slot_id not in self._slots:
            suffix = f"#{sub}" if sub is not None else ""
            raise KeyError(
                f"Asset '{root}{suffix}' not found in domain '{self.domain}'"
            )
        return self._slots[slot_id].resource

    def get_generation(self, asset_id: str) -> int | None:
        """Return the active generation of root ``asset_id``, or ``None``."""
        slot_id = self._aliases.get(asset_id)
        if slot_id is None:
            return None
        slot = self._slots.get(slot_id)
        return slot.generation if slot is not None else None

    def is_handle_live(self, asset_id: str, generation: int) -> bool:
        """Return True if ``asset_id`` (or its root) matches ``generation``."""
        root, _ = validate_asset_id(asset_id, allow_fragment=True)
        current = self.get_generation(root)
        return current is not None and current == generation

    def find_alias_by_uid(self, uid: str) -> str | None:
        """Return the first registered alias matching bare ``uid``, if any."""
        for alias, entry_uid in self._alias_uids.items():
            if entry_uid == uid:
                return alias
        return None

    def repoint_resource(
        self,
        asset_id: str,
        new_resource: R,
        *,
        make_handle: Callable[[str, str | None, int, R], H],
        new_dedup_key: DedupKey | None = None,
    ) -> R | None:
        """Swap an alias's underlying resource in place (e.g. atlas repacking).

        Returns the old resource so the caller can dispose of it after remapping
        dependent references, or ``None`` if ``asset_id`` was absent.
        """
        old_slot_id = self._aliases.get(asset_id)
        if old_slot_id is None:
            return None
        old_slot = self._slots.get(old_slot_id)
        if old_slot is None:
            return None
        old_resource = old_slot.resource
        if old_slot.dedup_key is not None:
            mapped = self._dedup_index.get(old_slot.dedup_key)
            if mapped == old_slot_id:
                self._dedup_index.pop(old_slot.dedup_key, None)

        old_slot.resource = new_resource
        old_slot.dedup_key = new_dedup_key
        old_slot.generation = self._next_generation()
        if new_dedup_key is not None:
            self._dedup_index[new_dedup_key] = old_slot_id

        for alias, sid in list(self._aliases.items()):
            if sid == old_slot_id:
                uid = self._alias_uids.get(alias)
                self._alias_handles[alias] = make_handle(
                    alias, uid, old_slot.generation, new_resource
                )
        return old_resource

    def update_sub_asset(self, root_id: str, sub_id: str, handle: H) -> None:
        """Replace an existing sub-asset handle without altering alias slots."""
        key = (root_id, sub_id)
        if key not in self._sub_assets:
            raise KeyError(
                f"Sub-asset '{root_id}#{sub_id}' not found in domain '{self.domain}'"
            )
        self._sub_assets[key] = handle

    def unregister(
        self,
        asset_id: str,
        /,
        *,
        dispose: Callable[[R], None],
    ) -> bool:
        """Remove ``asset_id`` (and owned sub-assets), disposing if refcount hits 0."""
        root, sub = validate_asset_id(asset_id, allow_fragment=True)
        if sub is not None:
            removed = self._sub_assets.pop((root, sub), None)
            if removed is None:
                return False
            subs = self._root_subs.get(root)
            if subs is not None:
                subs.discard(sub)
                if not subs:
                    self._root_subs.pop(root, None)
            return True

        slot_id = self._aliases.get(root)
        if slot_id is None:
            return False
        self._decrement_slot(slot_id, dispose=dispose)
        self._aliases.pop(root, None)
        self._aliases_folded.pop(root.casefold(), None)
        self._alias_uids.pop(root, None)
        self._alias_handles.pop(root, None)
        for sub_id in list(self._root_subs.pop(root, ())):
            self._sub_assets.pop((root, sub_id), None)
        return True

    def clear(self, *, dispose: Callable[[R], None]) -> None:
        """Unregister all aliases and sub-assets, disposing each live slot once."""
        slots = list(self._slots.values())
        self._aliases.clear()
        self._aliases_folded.clear()
        self._alias_uids.clear()
        self._alias_handles.clear()
        self._sub_assets.clear()
        self._root_subs.clear()
        self._slots.clear()
        self._dedup_index.clear()
        for slot in slots:
            dispose(slot.resource)
