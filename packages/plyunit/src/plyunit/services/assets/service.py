"""Raylib implementation of texture assets and atlas management."""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import PurePosixPath
from types import MappingProxyType
from typing import TYPE_CHECKING, Any

import raylib as rl

from plyunit.core.types import ColorType, RectType
from plyunit.core.units import ServiceUnit
from plyunit.handler import Image, Texture2D
from plyunit.services.assets._atlas import pack_shelf
from plyunit.services.assets.schemas import TextureProperty, _coerce_enum_int
from plyunit.utils import ffi, full_rect, iter_region_rects, shift_rect
from plyunit.utils.asset_registry import AssetRegistry, DedupKey
from plyunit.utils.exceptions import DuplicateAssetError
from plyunit.utils.io import (
    glob,
    is_dir,
    is_file,
    list_dir,
    read_bytes_with_hash,
    read_json,
    resolve_asset_uri,
)
from plyunit.utils.meta_registry import META_FILENAME
from plyunit.utils.vfs_uri import (
    ASSET_SCHEME,
    compute_content_hash,
    default_asset_id_from_path,
    is_asset_uri,
    normalize_rel_posix_path,
    validate_asset_id,
)

if TYPE_CHECKING:
    from plyunit.services.assets._atlas import AtlasPage, AtlasPlacement
    from plyunit.services.assets.schemas import ImageConfig, SpriteSheetConfig
    from plyunit.services.particles.service import ParticlePool

__all__ = ("Assets",)

logger = logging.getLogger(__name__)

TRANSPARENT: ColorType = (0, 0, 0, 0)


@dataclass(slots=True)
class _TextureSlot:
    raw_texture: rl.Texture
    width: int
    height: int
    format_id: int
    metadata: TextureProperty
    parent_id: str | None = None
    source_rect: RectType | None = None
    owns_texture: bool = True


def _resolve_config_image_uri(image_ref: str, config_rel_posix: str | None) -> str:
    """Resolve ``image_path`` inside a JSON config strictly under ``vfs://``."""
    if is_asset_uri(image_ref):
        return image_ref
    norm_ref = normalize_rel_posix_path(image_ref)
    root_uri = f"{ASSET_SCHEME}{norm_ref}"
    if is_file(root_uri):
        return root_uri
    if config_rel_posix is not None:
        parent = PurePosixPath(config_rel_posix).parent
        if str(parent) != ".":
            sidecar_path = normalize_rel_posix_path((parent / norm_ref).as_posix())
            sidecar_uri = f"{ASSET_SCHEME}{sidecar_path}"
            if is_file(sidecar_uri):
                return sidecar_uri
    return root_uri


class Assets(ServiceUnit):
    """Raylib-backed texture asset manager using strict ``vfs://``/``uid://`` URIs.

    Root textures live under canonical ``asset_id`` (default: extensionless
    POSIX path relative to the single VFS root). Spritesheet regions live under
    disjoint ``root#region`` sub-asset keys so root loads can never overwrite or
    detach regions. Identical content + ``TextureProperty`` share one GPU
    texture via refcounting.
    """

    def __init__(
        self,
        *,
        texture_default: TextureProperty | None = None,
    ) -> None:
        """Initialize the asset manager."""
        super().__init__(name="Assets", tags={"service", "asset_manager", "assets"})
        self._registry: AssetRegistry[_TextureSlot, Texture2D] = AssetRegistry(
            "texture"
        )
        self._texture_owners: dict[int, str] = {}
        self._sheet_region_order: dict[str, list[str]] = {}
        self._config_uris: dict[str, str] = {}
        self._atlases: set[str] = set()
        self._missing_logged: set[str] = set()
        self._texture_default = replace(texture_default or TextureProperty())

    def _make_handle(
        self,
        asset_id: str,
        uid: str | None,
        generation: int,
        slot: _TextureSlot,
    ) -> Texture2D:
        parent_id = slot.parent_id if slot.parent_id is not None else asset_id
        source_rect = (
            slot.source_rect
            if slot.source_rect is not None
            else full_rect(slot.width, slot.height)
        )
        return Texture2D(
            raw_texture=slot.raw_texture,
            texture_id=asset_id,
            parent_id=parent_id,
            source_rect=source_rect,
            metadata=slot.metadata,
            _owns_texture=slot.owns_texture and parent_id == asset_id,
            uid=uid,
            generation=generation,
        )

    def _dispose_slot(self, slot: _TextureSlot) -> None:
        if not slot.owns_texture:
            return
        self._texture_owners.pop(self._texture_key(slot.raw_texture), None)
        try:
            self._unload_texture(slot.raw_texture)
        except Exception:
            logger.warning("Failed to unload GPU texture", exc_info=True)

    @property
    def all_assets(self) -> MappingProxyType[str, Texture2D]:
        """Read-only view of all root and ``root#sub`` texture handles."""
        merged: dict[str, Texture2D] = dict(self._registry.aliases)
        for (root_id, sub_id), handle in self._registry.sub_assets.items():
            merged[f"{root_id}#{sub_id}"] = handle
        return MappingProxyType(merged)

    def set_default_texture(self, config: TextureProperty) -> None:
        """Set the default texture parameters used when an asset gives none."""
        self._check_texture_params(config)
        self._texture_default = replace(config)
        logger.info("Default texture parameters updated: %s", config)

    def _resolve_lookup_id(self, asset_id: str) -> str:
        if asset_id.startswith("uid://"):
            rel_path, sub, uid = resolve_asset_uri(asset_id)
            root_id = (
                self._registry.find_alias_by_uid(uid) if uid is not None else None
            ) or default_asset_id_from_path(rel_path)
            return f"{root_id}#{sub}" if sub is not None else root_id
        return asset_id

    def get_asset(self, asset_id: str) -> Texture2D:
        """Get a texture handle by ``asset_id``, ``sheet#region``, or ``uid://``."""
        resolved = self._resolve_lookup_id(asset_id)
        try:
            return self._registry.get(resolved)
        except KeyError:
            if resolved not in self._missing_logged:
                self._missing_logged.add(resolved)
                logger.error("Asset ID '%s' not found in cache", resolved)
            raise KeyError(f"Asset ID '{resolved}' not found") from None

    def get_config_uri_for(self, asset_id: str) -> str | None:
        """Return the ``vfs://`` config URI an asset was loaded from, or ``None``."""
        return self._config_uris.get(self._resolve_lookup_id(asset_id))

    def get_source_rect(self, asset_id: str) -> RectType | None:
        """Get the source rect of an asset, or ``None`` if unknown."""
        resolved = self._resolve_lookup_id(asset_id)
        handle = self._registry.get_or_none(resolved)
        return handle.source_rect if handle is not None else None

    def get_region_parent(self, asset_id: str) -> str:
        """Get the parent spritesheet/atlas ID, or ``asset_id`` if not a region."""
        resolved = self._resolve_lookup_id(asset_id)
        handle = self._registry.get_or_none(resolved)
        return (handle.parent_id or resolved) if handle is not None else resolved

    def get_spritesheet_regions(self, sheet_id: str) -> tuple[str, ...]:
        """Return ordered qualified ``sheet#region`` IDs for ``sheet_id``."""
        resolved = self._resolve_lookup_id(sheet_id)
        order = self._sheet_region_order.get(resolved)
        if order is None:
            raise KeyError(f"Spritesheet '{resolved}' not found")
        return tuple(f"{resolved}#{rid}" for rid in order)

    def get_spritesheet_frames(
        self,
        sheet_id: str,
        region_ids: Sequence[str] | None = None,
    ) -> tuple[Texture2D, ...]:
        """Return ordered ``Texture2D`` frame handles for a loaded spritesheet."""
        resolved_sheet = self._resolve_lookup_id(sheet_id)
        order = self._sheet_region_order.get(resolved_sheet)
        if order is None:
            raise KeyError(f"Spritesheet '{resolved_sheet}' not found")
        member_set = set(order)
        if region_ids is None:
            target_subs = tuple(order)
        else:
            targets: list[str] = []
            for raw_rid in region_ids:
                root_part, sub_part = validate_asset_id(raw_rid, allow_fragment=True)
                if sub_part is not None:
                    if root_part != resolved_sheet:
                        raise ValueError(
                            f"Region '{raw_rid}' does not belong to "
                            f"spritesheet '{resolved_sheet}'"
                        )
                    sub = sub_part
                else:
                    sub = root_part
                if sub not in member_set:
                    raise KeyError(
                        f"Region '{resolved_sheet}#{sub}' not found in spritesheet"
                    )
                targets.append(sub)
            target_subs = tuple(targets)

        if not target_subs:
            raise ValueError(f"Spritesheet '{resolved_sheet}' has no regions")
        return tuple(self.get_asset(f"{resolved_sheet}#{sub}") for sub in target_subs)

    def __getitem__(self, asset_id: str) -> Texture2D:
        return self.get_asset(asset_id)

    def is_valid(self, asset_id: str) -> bool:
        """Return ``True`` if ``asset_id`` exists and its GPU texture is valid."""
        resolved = self._resolve_lookup_id(asset_id)
        handle = self._registry.get_or_none(resolved)
        if handle is None or not handle.is_valid:
            return False
        if not self._registry.is_handle_live(resolved, handle.generation):
            return False
        return bool(rl.IsTextureValid(handle.raw_texture))

    def clear_all(self) -> None:
        """Unload all assets and clear metadata caches."""
        self._registry.clear(dispose=self._dispose_slot)
        self._texture_owners.clear()
        self._sheet_region_order.clear()
        self._config_uris.clear()
        self._atlases.clear()
        self._missing_logged.clear()
        logger.info("All assets unloaded and cache cleared.")

    def destroy(self) -> None:
        self.clear_all()
        super().destroy()

    def unload_asset(self, asset_id: str) -> None:
        """Remove an alias or ``root#sub``; VRAM frees only when refcount hits 0."""
        resolved = self._resolve_lookup_id(asset_id)
        self._missing_logged.discard(resolved)
        root, sub = validate_asset_id(resolved, allow_fragment=True)
        if sub is not None:
            if self._registry.unregister(resolved, dispose=self._dispose_slot):
                self._config_uris.pop(resolved, None)
                order = self._sheet_region_order.get(root)
                if order is not None and sub in order:
                    order.remove(sub)
            return

        if root in self._atlases:
            members = [
                aid
                for aid, handle in list(self._registry.aliases.items())
                if aid != root and handle.parent_id == root
            ]
            for member_id in members:
                self.unload_asset(member_id)

        removed_subs = self._sheet_region_order.pop(root, ())
        for rid in removed_subs:
            self._config_uris.pop(f"{root}#{rid}", None)
            self._missing_logged.discard(f"{root}#{rid}")
        self._config_uris.pop(root, None)
        self._atlases.discard(root)
        self._registry.unregister(root, dispose=self._dispose_slot)

    @staticmethod
    def _texture_key(raw_texture: rl.Texture) -> int:
        return raw_texture.id

    def store_texture(
        self,
        asset_id: str,
        texture: Texture2D,
        *,
        replace: bool = False,
    ) -> Texture2D:
        """Store an externally created owned ``Texture2D`` in the cache."""
        validate_asset_id(asset_id, allow_fragment=False)
        if texture is None:
            raise ValueError(f"Texture for asset '{asset_id}' must not be None")
        if not isinstance(texture, Texture2D):
            raise TypeError("Raylib assets require a Texture2D handle")
        if not texture._is_root or not texture._owns_texture:
            raise ValueError(
                "A borrowed texture cannot transfer ownership of its parent"
            )
        if not rl.IsTextureValid(texture.raw_texture):
            raise ValueError(f"Texture for asset '{asset_id}' is invalid")

        tex_key = self._texture_key(texture.raw_texture)
        owner = self._texture_owners.get(tex_key)
        if owner is not None and owner != asset_id:
            raise ValueError(f"Texture is already owned by asset '{owner}'")
        if not replace and self._registry.has(asset_id):
            raise DuplicateAssetError("texture", asset_id)
        if replace and owner == asset_id:
            existing = self._registry.get_or_none(asset_id)
            if existing is not None:
                self._missing_logged.discard(asset_id)
                return existing

        def _factory() -> _TextureSlot:
            slot = _TextureSlot(
                raw_texture=texture.raw_texture,
                width=texture.width,
                height=texture.height,
                format_id=texture.format_id,
                metadata=texture.metadata,
                owns_texture=True,
            )
            self._texture_owners[tex_key] = asset_id
            return slot

        handle = self._registry.register(
            asset_id,
            dedup_key=None,
            uid=texture.uid,
            factory=_factory,
            make_handle=self._make_handle,
            dispose=self._dispose_slot,
            replace=replace,
        )
        self._missing_logged.discard(asset_id)
        logger.debug("Stored external texture for asset '%s'", asset_id)
        return handle

    def store_textures(
        self,
        textures: Mapping[str, Texture2D],
        *,
        replace: bool = False,
    ) -> None:
        """Store multiple GPU textures at once."""
        for asset_id, texture in textures.items():
            if texture is None:
                raise ValueError(f"Texture for asset '{asset_id}' must not be None")
        for asset_id, texture in textures.items():
            self.store_texture(asset_id, texture, replace=replace)

    @staticmethod
    def _unload_texture(raw_texture: Any) -> None:
        if raw_texture is not None:
            rl.UnloadTexture(raw_texture)

    @staticmethod
    def _check_texture_params(prop: TextureProperty) -> None:
        from raylib.enums import TextureFilter, TextureWrap

        _coerce_enum_int(prop.filter, TextureFilter, "texture filter")
        _coerce_enum_int(prop.wrap, TextureWrap, "texture wrap")

    @classmethod
    def _apply_texture_params(cls, raw_texture: Any, prop: TextureProperty) -> None:
        cls._check_texture_params(prop)
        rl.SetTextureFilter(raw_texture, int(prop.filter))
        rl.SetTextureWrap(raw_texture, int(prop.wrap))

    def _upload_slot(
        self, image: Image, asset_id: str, prop: TextureProperty
    ) -> _TextureSlot:
        validate_asset_id(asset_id, allow_fragment=False)
        self._check_texture_params(prop)
        prop = replace(prop)
        raw = rl.LoadTextureFromImage(image.raw_image)
        try:
            if not rl.IsTextureValid(raw):
                raise ValueError(f"Failed to upload texture for asset '{asset_id}'")
            if prop.mipmap:
                rl.GenTextureMipmaps(ffi.ptr(raw))
            self._apply_texture_params(raw, prop)
            slot = _TextureSlot(
                raw_texture=raw,
                width=raw.width,
                height=raw.height,
                format_id=raw.format,
                metadata=prop,
                owns_texture=True,
            )
            self._texture_owners[self._texture_key(raw)] = asset_id
            return slot
        except BaseException:
            self._unload_texture(raw)
            raise

    def _prepare_image(self, image: Image, prop: TextureProperty) -> None:
        image.apply_filters(replace_color=(prop.color_key, TRANSPARENT))
        if prop.premultiply_alpha:
            image.apply_alpha(premultiply=True)

    def _slot_from_owned_image(
        self,
        image: Image,
        asset_id: str,
        prop: TextureProperty,
        *,
        source: str,
        regions: Sequence[tuple[str, RectType]] = (),
    ) -> _TextureSlot:
        try:
            if not image.is_valid():
                raise ValueError(f"Failed to decode image '{source}'")
            self._validate_region_bounds(regions, image.width, image.height)
            self._prepare_image(image, prop)
            return self._upload_slot(image, asset_id, prop)
        finally:
            image.unload()

    def _register_encoded(
        self,
        asset_id: str,
        data: bytes,
        suffix: str,
        content_hash: str,
        prop: TextureProperty,
        *,
        uid: str | None,
        primary_path: str | None,
        source: str,
        regions: Sequence[tuple[str, RectType]] = (),
        replace: bool = False,
    ) -> Texture2D:
        dedup_key: DedupKey = (f"hash:{content_hash}", prop.dedup_tuple())

        def _factory() -> _TextureSlot:
            image = Image.from_memory(data, suffix)
            return self._slot_from_owned_image(
                image, asset_id, prop, source=source, regions=regions
            )

        handle = self._registry.register(
            asset_id,
            dedup_key=dedup_key,
            uid=uid,
            primary_path=primary_path,
            factory=_factory,
            make_handle=self._make_handle,
            dispose=self._dispose_slot,
            replace=replace,
        )
        self._missing_logged.discard(asset_id)
        return handle

    def load_asset(
        self,
        uri: str,
        *,
        asset_id: str | None = None,
        replace: bool = False,
    ) -> Texture2D:
        """Load an image or JSON asset config from a ``vfs://`` or ``uid://`` URI."""
        rel_posix, _, uid = resolve_asset_uri(uri)
        if PurePosixPath(rel_posix).suffix.lower() == ".json":
            config = dict(read_json(uri))
            config["_config_uri"] = uri
            config["_config_rel"] = rel_posix
            config["_config_uid"] = uid
            handle, _ = self._load_config(config, asset_id=asset_id, replace=replace)
            return handle
        return self._load_image_asset(
            uri, rel_posix, uid=uid, asset_id=asset_id, replace=replace
        )

    def load_spritesheet(
        self,
        uri: str,
        *,
        asset_id: str | None = None,
        replace: bool = False,
    ) -> Texture2D:
        """Load a spritesheet from a ``vfs://`` or ``uid://`` JSON config URI."""
        rel_posix, _, uid = resolve_asset_uri(uri)
        config = dict(read_json(uri))
        config.setdefault("type", "spritesheet")
        config["_config_uri"] = uri
        config["_config_rel"] = rel_posix
        config["_config_uid"] = uid
        handle, _ = self._load_config(config, asset_id=asset_id, replace=replace)
        return handle

    def load_from_dict(
        self,
        data: ImageConfig | SpriteSheetConfig | Mapping[str, Any],
        *,
        asset_id: str | None = None,
        replace: bool = False,
    ) -> Texture2D:
        """Load an image or spritesheet from a config mapping."""
        handle, _ = self._load_config(dict(data), asset_id=asset_id, replace=replace)
        return handle

    def _load_config(
        self,
        raw: dict[str, Any],
        *,
        asset_id: str | None,
        replace: bool,
    ) -> tuple[Texture2D, str]:
        config_uri: str | None = raw.get("_config_uri")
        config_rel: str | None = raw.get("_config_rel")
        config_uid: str | None = raw.get("_config_uid")

        image_ref = raw.get("image_path")
        if not image_ref:
            name = config_uri or raw.get("id", "<dict>")
            raise ValueError(f"image_path is required in config '{name}'")

        if asset_id is not None:
            resolved_id = asset_id
        elif raw.get("id"):
            resolved_id = str(raw["id"])
        elif config_rel is not None:
            resolved_id = default_asset_id_from_path(config_rel)
        else:
            raise ValueError(
                "Asset ID is required (asset_id, data['id'], or config URI)"
            )
        validate_asset_id(resolved_id, allow_fragment=False)

        kind = raw.get("type", "image")
        if kind not in {"image", "spritesheet"}:
            raise ValueError(f"Unknown asset config type: {kind!r}")
        regions = (
            list(iter_region_rects(raw.get("regions", {})))
            if kind == "spritesheet"
            else []
        )
        seen_regions: set[str] = set()
        for region_id, _ in regions:
            validate_asset_id(region_id, allow_fragment=False)
            if region_id in seen_regions:
                raise DuplicateAssetError("texture", f"{resolved_id}#{region_id}")
            seen_regions.add(region_id)

        image_uri = _resolve_config_image_uri(str(image_ref), config_rel)
        image_rel, _, image_uid = resolve_asset_uri(image_uri)
        if not is_file(image_uri):
            raise FileNotFoundError(
                f"Image file '{image_uri}' not found for asset '{resolved_id}'"
            )

        prop = TextureProperty.from_dict(
            raw.get("texture") or {}, default=self._texture_default
        )
        data, content_hash = read_bytes_with_hash(image_uri)
        suffix = PurePosixPath(image_rel).suffix.lower()
        try:
            root = self._register_encoded(
                resolved_id,
                data,
                suffix,
                content_hash,
                prop,
                uid=config_uid or image_uid,
                primary_path=image_rel,
                source=image_uri,
                regions=regions,
                replace=replace,
            )
        finally:
            del data

        if config_uri is not None:
            self._config_uris[resolved_id] = config_uri

        if kind == "spritesheet":
            order: list[str] = []
            for region_id, rect in regions:
                qualified = f"{resolved_id}#{region_id}"
                region_handle = root.derive(
                    texture_id=qualified,
                    parent_id=resolved_id,
                    source_rect=rect,
                    uid=root.uid,
                    generation=root.generation,
                    sub_asset=region_id,
                )
                self._registry.register_sub_asset(
                    resolved_id, region_id, region_handle, replace=replace
                )
                order.append(region_id)
                if config_uri is not None:
                    self._config_uris[qualified] = config_uri
            self._sheet_region_order[resolved_id] = order
            logger.info(
                "Loaded spritesheet '%s' with %d regions", resolved_id, len(regions)
            )
        else:
            logger.info("Loaded asset '%s'", resolved_id)
        return root, image_rel

    @staticmethod
    def _validate_region_bounds(
        regions: Sequence[tuple[str, RectType]], width: int, height: int
    ) -> None:
        for region_id, (x, y, w, h) in regions:
            if (
                x < 0
                or y < 0
                or w <= 0
                or h <= 0
                or x + w > width
                or y + h > height
                or any(not float(value).is_integer() for value in (x, y, w, h))
            ):
                raise ValueError(
                    f"Region '{region_id}' is outside the image pixel bounds"
                )

    def _load_image_asset(
        self,
        uri: str,
        rel_posix: str,
        *,
        uid: str | None,
        asset_id: str | None,
        replace: bool,
    ) -> Texture2D:
        if not is_file(uri):
            raise FileNotFoundError(f"Image file not found: {uri}")
        resolved_id = asset_id or default_asset_id_from_path(rel_posix)
        validate_asset_id(resolved_id, allow_fragment=False)
        data, content_hash = read_bytes_with_hash(uri)
        suffix = PurePosixPath(rel_posix).suffix.lower()
        try:
            handle = self._register_encoded(
                resolved_id,
                data,
                suffix,
                content_hash,
                self._texture_default,
                uid=uid,
                primary_path=rel_posix,
                source=uri,
                replace=replace,
            )
        finally:
            del data
        logger.info("Loaded asset '%s'", resolved_id)
        return handle

    def load_folder(
        self,
        uri: str,
        *,
        allow_extensions: Sequence[str],
        replace: bool = False,
    ) -> tuple[Texture2D, ...]:
        """Load all assets from a ``vfs://`` folder (skipping ``.meta.json``)."""
        if not is_dir(uri):
            raise FileNotFoundError(f"Folder not found: {uri}")
        extensions = {ext.lower() for ext in allow_extensions}
        loaded: list[Texture2D] = []
        config_images: set[str] = set()

        for config_uri in glob(uri, None, "*.json"):
            rel_posix, _, uid = resolve_asset_uri(config_uri)
            if PurePosixPath(rel_posix).name == META_FILENAME:
                continue
            config = dict(read_json(config_uri))
            if not config.get("image_path"):
                logger.debug("Skipping JSON without image_path: %s", config_uri)
                continue
            config["_config_uri"] = config_uri
            config["_config_rel"] = rel_posix
            config["_config_uid"] = uid
            handle, image_rel = self._load_config(
                config, asset_id=None, replace=replace
            )
            config_images.add(image_rel)
            loaded.append(handle)

        for entry_uri in list_dir(uri):
            if not is_file(entry_uri):
                continue
            rel_posix, _, uid = resolve_asset_uri(entry_uri)
            if PurePosixPath(rel_posix).suffix.lower() not in extensions:
                continue
            if rel_posix in config_images:
                continue
            loaded.append(
                self._load_image_asset(
                    entry_uri, rel_posix, uid=uid, asset_id=None, replace=replace
                )
            )
        return tuple(loaded)

    def load_from_memory(
        self,
        asset_id: str,
        data: bytes,
        file_type: str,
        *,
        texture: TextureProperty | None = None,
        replace: bool = False,
    ) -> Texture2D:
        """Create a texture asset from encoded image bytes (deduped by content hash)."""
        validate_asset_id(asset_id, allow_fragment=False)
        if not data:
            raise ValueError(f"Image data for asset '{asset_id}' is empty")
        suffix = file_type if file_type.startswith(".") else f".{file_type}"
        content_hash = compute_content_hash(data)
        handle = self._register_encoded(
            asset_id,
            data,
            suffix.lower(),
            content_hash,
            texture or self._texture_default,
            uid=None,
            primary_path=None,
            source=f"memory:{asset_id}",
            replace=replace,
        )
        logger.info("Loaded asset '%s' from memory", asset_id)
        return handle

    def load_from_image(
        self,
        asset_id: str,
        image: Image,
        *,
        texture: TextureProperty | None = None,
        take_ownership: bool = False,
        replace: bool = False,
    ) -> Texture2D:
        """Upload a CPU image as a GPU texture asset."""
        validate_asset_id(asset_id, allow_fragment=False)
        try:
            if not image.is_valid():
                raise ValueError(f"Image for asset '{asset_id}' is invalid")
            prop = texture or self._texture_default
            handle = self._registry.register(
                asset_id,
                dedup_key=None,
                uid=None,
                factory=lambda: self._upload_slot(image, asset_id, prop),
                make_handle=self._make_handle,
                dispose=self._dispose_slot,
                replace=replace,
            )
        finally:
            if take_ownership:
                image.unload()
        logger.info("Loaded asset '%s' from image", asset_id)
        return handle

    def create_solid_color(
        self,
        asset_id: str,
        width: int,
        height: int,
        color: ColorType,
        *,
        replace: bool = False,
    ) -> Texture2D:
        """Create a ``width x height`` single-color texture asset."""
        if width <= 0 or height <= 0:
            raise ValueError(f"Dimensions must be > 0, got: {width}x{height}")
        image = Image.gen_color(width, height, color)
        return self.load_from_image(
            asset_id, image, take_ownership=True, replace=replace
        )

    def copy_image(self, asset_id: str) -> Image:
        """Read an asset (its region only) back into a new CPU image."""
        handle = self.get_asset(asset_id)
        image = Image.from_texture(handle)
        try:
            if not image.is_valid():
                raise ValueError(f"Failed to read image for asset '{asset_id}'")
            if handle.source_rect != full_rect(handle.width, handle.height):
                image.transform(crop_rect=handle.source_rect)
        except BaseException:
            image.unload()
            raise
        return image

    def update_from_image(self, asset_id: str, image: Image) -> None:
        """Re-upload pixels of an asset (its region only) from ``image``."""
        handle = self.get_asset(asset_id)
        if not image.is_valid():
            raise ValueError(f"Image for asset '{asset_id}' is invalid")
        x, y, w, h = handle.source_rect
        if (image.width, image.height) != (int(w), int(h)):
            raise ValueError(
                f"Image size {image.width}x{image.height} does not match "
                f"asset '{asset_id}' ({int(w)}x{int(h)})"
            )
        if image.format_id != handle.format_id:
            raise ValueError(f"Image pixel format does not match asset '{asset_id}'")
        rl.UpdateTextureRec(handle.raw_texture, (x, y, w, h), image.raw_image.data)

    def build_texture_atlas(
        self,
        asset_ids: Sequence[str] | None = None,
        *,
        atlas_id: str,
        max_size: int,
        padding: int,
    ) -> list[str]:
        """Pack loaded textures into in-memory atlas page(s), bumping generations."""
        validate_asset_id(atlas_id, allow_fragment=False)
        if max_size <= 0:
            raise ValueError(f"max_size must be positive: {max_size}")
        if padding < 0:
            raise ValueError(f"padding must be non-negative, got: {padding}")

        entries = self._atlas_entries(self._collect_atlas_roots(asset_ids), max_size)
        if not entries:
            logger.warning("build_texture_atlas: no eligible assets to pack.")
            return []

        pages, placements = pack_shelf(entries, max_size=max_size, padding=padding)
        placements_by_page: defaultdict[int, list[tuple[str, AtlasPlacement]]] = (
            defaultdict(list)
        )
        for root_id, placement in placements.items():
            placements_by_page[placement.page].append((root_id, placement))

        page_ids: list[str] = []
        page_slots: list[_TextureSlot] = []
        page_handles: list[Texture2D] = []
        try:
            for index, page in enumerate(pages):
                page_id = self._unique_atlas_id(atlas_id, index, page_ids)
                slot = self._compose_atlas_page(
                    page_id, page, placements_by_page[index]
                )
                page_ids.append(page_id)
                page_slots.append(slot)
        except BaseException:
            for slot in page_slots:
                self._unload_texture(slot.raw_texture)
            raise

        for page_id, slot in zip(page_ids, page_slots, strict=True):
            handle = self._registry.register(
                page_id,
                dedup_key=None,
                uid=None,
                factory=lambda s=slot: s,
                make_handle=self._make_handle,
                dispose=self._dispose_slot,
            )
            self._atlases.add(page_id)
            page_handles.append(handle)

        old_textures, delta_map, texture_map = self._repoint_to_atlas(
            placements, page_ids, page_handles
        )
        try:
            self._remap_animation_references(delta_map, texture_map)
            particles: ParticlePool | None = self.one_or_none("@ParticlePool")
            if particles:
                particles._remap_atlas_references(self, delta_map, texture_map)
        finally:
            for raw_texture in old_textures.values():
                self._unload_texture(raw_texture)

        logger.info(
            "Texture atlas built: %d assets -> %d pages, %d old textures unloaded.",
            len(entries),
            len(pages),
            len(old_textures),
        )
        return page_ids

    def _collect_atlas_roots(self, asset_ids: Sequence[str] | None) -> list[str]:
        if asset_ids is None:
            return [
                aid
                for aid, handle in self._registry.aliases.items()
                if handle._is_root and aid not in self._atlases
            ]

        roots: dict[str, None] = {}
        for raw_id in asset_ids:
            resolved = self._resolve_lookup_id(raw_id)
            handle = self._registry.get(resolved)
            root_id = handle.parent_id or resolved.split("#", 1)[0]
            if root_id in self._atlases:
                logger.debug("Asset '%s' is already in an atlas; skipped.", raw_id)
                continue
            roots[root_id] = None
        return list(roots)

    def _atlas_entries(
        self, roots: Sequence[str], max_size: int
    ) -> list[tuple[str, int, int]]:
        entries: list[tuple[str, int, int]] = []
        seen_raw_ids: set[int] = set()
        for root_id in roots:
            handle = self._registry.get(root_id)
            raw_key = self._texture_key(handle.raw_texture)
            if raw_key in seen_raw_ids:
                continue
            width, height = handle.width, handle.height
            if width <= 0 or height <= 0:
                logger.warning(
                    "build_texture_atlas: asset '%s' has invalid dimensions (%dx%d)",
                    root_id,
                    width,
                    height,
                )
            elif width > max_size or height > max_size:
                logger.info(
                    "build_texture_atlas: asset '%s' (%dx%d) exceeds max_size=%d",
                    root_id,
                    width,
                    height,
                    max_size,
                )
            else:
                seen_raw_ids.add(raw_key)
                entries.append((root_id, width, height))
        return entries

    def _compose_atlas_page(
        self,
        page_id: str,
        page: AtlasPage,
        entries: Sequence[tuple[str, AtlasPlacement]],
    ) -> _TextureSlot:
        prop = replace(self._texture_default, mipmap=False)
        self._check_texture_params(prop)
        image = Image.gen_color(page.width, page.height, TRANSPARENT)
        try:
            if not image.is_valid():
                raise ValueError(f"Failed to create atlas page '{page_id}'")
            for root_id, placement in entries:
                self._blit_texture(image, self._registry.get(root_id), placement)
            return self._upload_slot(image, page_id, prop)
        finally:
            image.unload()

    def _blit_texture(
        self, dst_image: Image, handle: Texture2D, placement: AtlasPlacement
    ) -> None:
        source = Image.from_texture(handle)
        try:
            if not source.is_valid():
                raise ValueError(f"Failed to read texture '{handle.texture_id}'")
            dst_image.blit(source, (placement.x, placement.y))
        finally:
            source.unload()

    def _repoint_to_atlas(
        self,
        placements: Mapping[str, AtlasPlacement],
        page_ids: Sequence[str],
        page_handles: Sequence[Texture2D],
    ) -> tuple[
        dict[int, Any],
        dict[str, tuple[float, float]],
        dict[int, tuple[Texture2D, float, float]],
    ]:
        old_textures: dict[int, Any] = {}
        delta_map: dict[str, tuple[float, float]] = {}
        texture_map: dict[int, tuple[Texture2D, float, float]] = {}
        for root_id, placement in placements.items():
            old = self._registry.get(root_id)
            raw_key = self._texture_key(old.raw_texture)
            old_textures.setdefault(raw_key, old.raw_texture)

            page_id = page_ids[placement.page]
            page = page_handles[placement.page]
            dx = float(placement.x) - old.source_rect[0]
            dy = float(placement.y) - old.source_rect[1]
            new_rect = (
                float(placement.x),
                float(placement.y),
                float(placement.width),
                float(placement.height),
            )
            new_slot = _TextureSlot(
                raw_texture=page.raw_texture,
                width=page.width,
                height=page.height,
                format_id=page.format_id,
                metadata=page.metadata,
                parent_id=page_id,
                source_rect=new_rect,
                owns_texture=False,
            )
            self._registry.repoint_resource(
                root_id, new_slot, make_handle=self._make_handle
            )
            delta_map[root_id] = (dx, dy)
            texture_map[raw_key] = (page, dx, dy)
            self._texture_owners.pop(raw_key, None)

            new_root = self._registry.get(root_id)
            for sub_id in self._registry.get_sub_asset_ids(root_id):
                qualified = f"{root_id}#{sub_id}"
                old_sub = self._registry.get(qualified)
                self._registry.update_sub_asset(
                    root_id,
                    sub_id,
                    page.derive(
                        texture_id=qualified,
                        parent_id=page_id,
                        source_rect=shift_rect(old_sub.source_rect, dx, dy),
                        uid=old_sub.uid,
                        generation=new_root.generation,
                        sub_asset=sub_id,
                    ),
                )
                delta_map[qualified] = (dx, dy)
            logger.debug("Moved asset '%s' to atlas '%s'", root_id, page_id)
        return old_textures, delta_map, texture_map

    def _remap_animation_references(
        self,
        delta_map: Mapping[str, tuple[float, float]],
        texture_map: Mapping[int, tuple[Texture2D, float, float]],
    ) -> None:
        animations = self.one_or_none("@Animations")
        clips = getattr(animations, "clips", None)
        if not clips:
            return
        for clip in clips.values():
            for frame in clip.frames:
                delta: tuple[float, float] | None = None
                if frame.asset_id is not None:
                    delta = delta_map.get(frame.asset_id)
                if frame.texture is not None:
                    texture_delta = self._remap_frame_texture(frame, texture_map)
                    if delta is None:
                        delta = texture_delta
                if delta is not None and frame.source_rect is not None:
                    frame.source_rect = shift_rect(frame.source_rect, *delta)

    def _remap_frame_texture(
        self,
        frame: Any,
        texture_map: Mapping[int, tuple[Texture2D, float, float]],
    ) -> tuple[float, float] | None:
        old: Texture2D = frame.texture
        entry = texture_map.get(self._texture_key(old.raw_texture))
        if entry is None:
            return None
        page, dx, dy = entry
        frame.texture = page.derive(
            texture_id=old.texture_id,
            parent_id=page.texture_id,
            source_rect=shift_rect(old.source_rect, dx, dy),
            uid=old.uid,
            generation=page.generation,
        )
        return dx, dy

    def _unique_atlas_id(
        self, base: str, page_index: int, reserved: Sequence[str] = ()
    ) -> str:
        suffix = "" if page_index == 0 else f"_{page_index + 1}"
        candidate = f"{base}{suffix}"
        counter = 2
        while self._registry.has(candidate) or candidate in reserved:
            candidate = f"{base}{suffix}_{counter}"
            counter += 1
        return candidate
