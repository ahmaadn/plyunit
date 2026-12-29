"""Asset index service isolating all coupling to ``plyunit.Assets`` internals."""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import plyunit
from plyunit import Image
from plyunit.services.assets import TextureProperty
from plyunit.utils.io import read_json
from scripts.core import limits
from scripts.core.errors import AssetError
from scripts.core.models.asset_document import ImageDocument
from scripts.core.models.document import DocumentKind
from scripts.core.models.texture_params import (
    TextureFilterMode,
    TextureParams,
    TextureWrapMode,
)

if TYPE_CHECKING:
    from plyunit import Texture2D
    from scripts.core.models.scan_types import ScanEntry, ScanResult

__all__ = (
    "AssetEntry",
    "AssetService",
    "texture_params_from_property",
    "texture_property_from_params",
)

logger = logging.getLogger(__name__)


def texture_params_from_property(prop: TextureProperty) -> TextureParams:
    """Convert engine ``TextureProperty`` to pure core ``TextureParams``."""
    return TextureParams(
        filter=TextureFilterMode(int(prop.filter)),
        wrap=TextureWrapMode(int(prop.wrap)),
        mipmap=prop.mipmap,
        srgb=prop.srgb,
        premultiply_alpha=prop.premultiply_alpha,
        color_key=tuple(prop.color_key),  # type: ignore[arg-type]
    )


def texture_property_from_params(params: TextureParams) -> TextureProperty:
    """Convert pure core ``TextureParams`` to engine ``TextureProperty``."""
    return TextureProperty(
        filter=int(params.filter),
        wrap=int(params.wrap),
        mipmap=params.mipmap,
        srgb=params.srgb,
        premultiply_alpha=params.premultiply_alpha,
        color_key=params.color_key,
    )


@dataclass(slots=True)
class AssetEntry:
    """Editor metadata record for a loaded image or spritesheet asset."""

    image_path: Path
    config_path: Path | None
    type: Literal["image", "spritesheet"]
    texture: TextureParams
    name: str


class AssetService(plyunit.Assets):
    """Asset index fed by project scans, isolating ``plyunit.Assets`` internals."""

    def __init__(self, asset_base_path: Path = Path("./data")) -> None:
        super().__init__(asset_base_path)
        self.root: Path | None = None
        self.assets_root_rel: Path | None = None
        self._configs: dict[str, AssetEntry] = {}
        self._missing_ids: set[str] = set()
        self.generation: int = 0

    def build_image_document(self, asset_id: str) -> ImageDocument:
        """Create and texture-bind an :class:`ImageDocument` for ``asset_id``."""
        config = self.get_config_for(asset_id)
        if config is None:
            raise AssetError(f"Asset ID {asset_id!r} not found")
        doc = ImageDocument(
            kind=DocumentKind.IMAGE,
            asset_id=asset_id,
            image_path=config.image_path,
            config_path=config.config_path,
            asset_type=config.type,
            texture_property=config.texture.copy(),
            asset_name=config.name,
        )
        doc.bind_textures(self.get_asset(asset_id), self.get_regions(asset_id))
        return doc

    def sync_image_document(self, doc: ImageDocument) -> None:
        """Mirror a saved :class:`ImageDocument` back into the in-memory index.

        Ensures closing and reopening the image in the same session preserves
        its saved ``asset_type``, ``config_path``, metadata, and regions (and
        prevents duplicate ``name(1).json`` sidecars on subsequent saves).
        """
        asset_id = doc.asset_id
        old_children = (
            set(self._sheet_regions.pop(asset_id, ()))
            | set(self._sheet_region_order.pop(asset_id, ()))
            | set(self._regions.get(asset_id, ()))
        )
        for region_id in old_children:
            self._textures.pop(region_id, None)
            self._config_paths.pop(region_id, None)
            self._region_sheets.pop(region_id, None)
            self._missing_ids.discard(region_id)
            self._missing_logged.discard(region_id)
        if asset_id in self._regions:
            self._regions[asset_id].difference_update(old_children)

        self._configs[asset_id] = AssetEntry(
            image_path=doc.image_path.resolve(),
            config_path=doc.config_path,
            type=doc.asset_type,
            texture=doc.texture_property.copy(),
            name=doc.asset_name or asset_id,
        )
        if doc.config_path is not None:
            self._config_paths[asset_id] = doc.config_path

        if doc.asset_type == "spritesheet":
            self._sheet_regions[asset_id] = set()
            self._sheet_region_order[asset_id] = []
            root = self._textures.get(asset_id)
            if root is not None and root._is_root:
                for region in doc.regions:
                    region_id = str(region.texture_id)
                    if not region_id or region_id == asset_id:
                        continue
                    rect = tuple(region.source_rect)
                    if (
                        region_id in self._textures
                        and region_id not in self._sheet_regions[asset_id]
                    ):
                        logger.warning(
                            "Skipping region '%s' while syncing '%s': ID already used",
                            region_id,
                            asset_id,
                        )
                        continue
                    self._put(
                        root.derive(
                            texture_id=region_id,
                            parent_id=asset_id,
                            source_rect=rect,
                        )
                    )
                    self._sheet_regions[asset_id].add(region_id)
                    self._sheet_region_order[asset_id].append(region_id)
                    self._region_sheets[region_id] = asset_id
                    if doc.config_path is not None:
                        self._config_paths[region_id] = doc.config_path
                    self._missing_ids.discard(region_id)
                    self._missing_logged.discard(region_id)

        self.generation += 1

    def set_assets_root(self, assets_root: str) -> bool:
        if self.root is None:
            return False
        resolved = (self.root / assets_root).resolve()
        if resolved == self.assets_root_rel:
            return False
        self.assets_root_rel = resolved
        self.set_assets_path(assets_root)
        return True

    def reset_missing_cache(self) -> None:
        """Clear cached missing asset IDs so lookups warn once again."""
        self._missing_ids.clear()
        self._missing_logged.clear()

    def try_get_asset(self, asset_id: str) -> Texture2D | None:
        """Return the texture handle for ``asset_id``, or ``None`` if missing.

        Logs a single warning the first time a missing ``asset_id`` is
        requested and caches it until assets are refreshed, reloaded, or
        cleared. Avoids per-frame ``ERROR`` log spam from
        :meth:`plyunit.Assets.get_asset`.
        """
        if not asset_id:
            return None
        handle = self._textures.get(asset_id)
        if handle is not None:
            self._missing_ids.discard(asset_id)
            return handle
        if asset_id not in self._missing_ids:
            self._missing_ids.add(asset_id)
            logger.warning("Asset ID '%s' not found in cache", asset_id)
        return None

    def clear_all(self) -> None:
        super().clear_all()
        self._configs.clear()
        self._missing_ids.clear()
        self.generation += 1

    def unload_asset(self, asset_id: str) -> None:
        super().unload_asset(asset_id)
        self._configs.pop(asset_id, None)
        self._missing_ids.discard(asset_id)
        self.generation += 1

    def get_config_for(self, asset_id: str) -> AssetEntry | None:
        return self._configs.get(asset_id)

    def request_change_id(self, old_id: str, new_id: str) -> None:
        """Rename an asset ID consistently across all internal engine caches.

        Raises:
            AssetError: If ``new_id`` is empty, already in use, or ``old_id``
                does not exist.
        """
        cleaned = new_id.strip()
        if not cleaned:
            raise AssetError("Asset ID cannot be empty.")
        if cleaned == old_id:
            return
        if old_id not in self._textures and old_id not in self._configs:
            raise AssetError(f"Asset ID '{old_id}' does not exist.")
        if cleaned in self._textures or cleaned in self._configs:
            raise AssetError(f"Asset ID '{cleaned}' is already in use.")

        # 1. Primary texture map & handle texture_id
        if old_id in self._textures:
            handle = self._textures.pop(old_id)
            self._textures[cleaned] = replace(handle, texture_id=cleaned)

        # 2. Reverse owner map (GPU texture key -> asset_id)
        for tex_key, owner_id in list(self._texture_owners.items()):
            if owner_id == old_id:
                self._texture_owners[tex_key] = cleaned

        # 3. If old_id is a parent spritesheet / atlas page, re-key children
        child_ids: set[str] = set()
        if old_id in self._regions:
            children = self._regions.pop(old_id)
            self._regions[cleaned] = children
            child_ids |= children
        if old_id in self._sheet_regions:
            sheet_children = self._sheet_regions.pop(old_id)
            self._sheet_regions[cleaned] = sheet_children
            child_ids |= sheet_children
        if old_id in self._sheet_region_order:
            self._sheet_region_order[cleaned] = self._sheet_region_order.pop(old_id)
        for region_id in child_ids:
            region_handle = self._textures.get(region_id)
            if region_handle is not None and region_handle.parent_id == old_id:
                self._textures[region_id] = replace(region_handle, parent_id=cleaned)
        for region_id, sheet_id in list(self._region_sheets.items()):
            if sheet_id == old_id:
                self._region_sheets[region_id] = cleaned

        # 4. If old_id itself is a region inside a spritesheet, update parent refs
        if old_id in self._region_sheets:
            parent_sheet = self._region_sheets.pop(old_id)
            self._region_sheets[cleaned] = parent_sheet
            if parent_sheet in self._regions:
                self._regions[parent_sheet].discard(old_id)
                self._regions[parent_sheet].add(cleaned)
            if parent_sheet in self._sheet_regions:
                self._sheet_regions[parent_sheet].discard(old_id)
                self._sheet_regions[parent_sheet].add(cleaned)
            if parent_sheet in self._sheet_region_order:
                order = self._sheet_region_order[parent_sheet]
                self._sheet_region_order[parent_sheet] = [
                    cleaned if item == old_id else item for item in order
                ]

        # 5. Config paths, atlas membership, and editor metadata
        if old_id in self._config_paths:
            self._config_paths[cleaned] = self._config_paths.pop(old_id)
        if old_id in self._atlases:
            self._atlases.discard(old_id)
            self._atlases.add(cleaned)
        if old_id in self._configs:
            self._configs[cleaned] = self._configs.pop(old_id)
        self._missing_ids.discard(old_id)
        self._missing_ids.discard(cleaned)
        self._missing_logged.discard(old_id)
        self._missing_logged.discard(cleaned)
        self.generation += 1

        logger.info("Renamed asset ID '%s' -> '%s'", old_id, cleaned)

    def reload_asset_texture(
        self, asset_id: str, texture: TextureParams | TextureProperty
    ) -> Texture2D:
        """Reload an asset's GPU texture with updated texture settings."""
        self._check_asset_id(asset_id)
        entry = self._configs.get(asset_id)
        if entry is None:
            raise KeyError(f"Asset ID '{asset_id}' not found")
        old_handle = self.get_asset(asset_id)
        if not old_handle._is_root or asset_id in self._atlases:
            raise ValueError(f"Asset '{asset_id}' is not a standalone root texture")
        if not entry.image_path.is_file():
            raise FileNotFoundError(
                f"Image file '{entry.image_path.name}' not found for asset '{asset_id}'"
            )

        prop = (
            texture_property_from_params(texture)
            if isinstance(texture, TextureParams)
            else replace(texture)
        )
        self._check_texture_params(prop)
        new_root = self._texture_from_file(entry.image_path, asset_id, prop)

        old_key = self._texture_key(old_handle.raw_texture)
        new_key = self._texture_key(new_root.raw_texture)

        self._textures[asset_id] = new_root
        if old_key != new_key:
            self._texture_owners.pop(old_key, None)
        self._texture_owners[new_key] = asset_id

        child_ids = set(self._regions.get(asset_id, ())) | set(
            self._sheet_regions.get(asset_id, ())
        )
        for region_id in child_ids:
            old_region = self._textures.get(region_id)
            if old_region is not None:
                self._textures[region_id] = new_root.derive(
                    texture_id=region_id,
                    parent_id=asset_id,
                    source_rect=old_region.source_rect,
                )

        if old_key != new_key:
            try:
                self._unload_texture(old_handle.raw_texture)
            except Exception:
                logger.warning(
                    "Failed to unload previous texture '%s'", asset_id, exc_info=True
                )

        entry.texture = texture_params_from_property(prop)
        self._missing_ids.discard(asset_id)
        self._missing_logged.discard(asset_id)
        self.generation += 1
        logger.info("Reloaded texture for asset '%s'", asset_id)
        return new_root

    def load_asset_preview_image(self, asset_id: str) -> Image:
        entry = self._configs.get(asset_id)
        if entry is None:
            raise KeyError(f"Asset ID '{asset_id}' not found")
        if not entry.image_path.is_file():
            raise FileNotFoundError(
                f"Image file '{entry.image_path.name}' not found for asset '{asset_id}'"
            )
        image = Image.load(entry.image_path)
        if not image.is_valid():
            image.unload()
            raise ValueError(f"Failed to decode image '{entry.image_path.name}'")
        return image

    def create_preview_texture(
        self,
        image: Image,
        asset_id: str,
        *,
        texture: TextureParams | TextureProperty | None = None,
    ) -> Texture2D:
        self._check_asset_id(asset_id)
        if not image.is_valid():
            raise ValueError(f"Image for preview '{asset_id}' is invalid")
        if texture is None:
            prop = replace(self._texture_default)
        elif isinstance(texture, TextureParams):
            prop = texture_property_from_params(texture)
        else:
            prop = replace(texture)
        self._check_texture_params(prop)
        copy = image.copy()
        return self._texture_from_owned_image(
            copy, asset_id, prop, source=f"preview:{asset_id}"
        )

    def update_preview_params(
        self, preview: Texture2D, texture: TextureParams | TextureProperty
    ) -> Texture2D:
        prop = (
            texture_property_from_params(texture)
            if isinstance(texture, TextureParams)
            else replace(texture)
        )
        self._apply_texture_params(preview.raw_texture, prop)
        return replace(preview, metadata=prop)

    def unload_preview_texture(self, preview: Texture2D | None) -> None:
        if preview is None:
            return
        try:
            self._unload_texture(preview.raw_texture)
        except Exception:
            logger.warning(
                "Failed to unload preview texture '%s'",
                preview.texture_id,
                exc_info=True,
            )

    def get_region_ids(self, asset_id: str) -> set[str] | None:
        return self._sheet_regions.get(asset_id)

    def get_regions(self, asset_id: str) -> list[Texture2D]:
        if asset_id not in self._sheet_regions:
            return []
        ids = self.get_spritesheet_regions(asset_id)
        return [self._textures[rid] for rid in ids if rid in self._textures]

    def load_from_scan(self, scan: ScanResult) -> None:
        self.reset_missing_cache()
        images = scan.images
        image_config = list(scan.image_configs)

        loaded_image_paths, not_loaded_config = self._load_image_configs(image_config)
        for item in not_loaded_config:
            if item in scan.image_configs:
                scan.image_configs.remove(item)
            if item not in scan.json_files:
                scan.json_files.append(item)

        standalone_count = self._load_scan_images(
            images,
            loaded_image_paths=loaded_image_paths,
        )
        self.generation += 1
        logger.info(
            "Folder processed (%d config assets, %d standalone images)",
            len(loaded_image_paths),
            standalone_count,
        )

    def _resolve_config_image_path(self, image_path: str, config_path: Path) -> Path:
        raw = Path(image_path)
        candidates: list[Path] = []
        if raw.is_absolute():
            candidates.append(raw)
        else:
            config_dir = config_path.resolve().parent
            candidates.append((config_dir / raw).resolve())
            candidates.append((config_dir / raw.name).resolve())
            candidates.append((self._base.resolve() / raw).resolve())

        for candidate in candidates:
            if candidate.is_file():
                return candidate
        return candidates[0]

    def _load_image_configs(
        self, image_config: list[ScanEntry]
    ) -> tuple[set[Path], list[ScanEntry]]:
        failed_configs: list[ScanEntry] = []
        loaded_image_paths: set[Path] = set()
        for config in image_config:
            try:
                config_data = read_json(str(config.path))
                if not config_data.get("image_path"):
                    logger.debug("image_path is required in config: '%s'", config.path)
                    failed_configs.append(config)
                    continue

                config_data["config_path"] = config.path
                image_path = self._resolve_config_image_path(
                    str(config_data["image_path"]), config.path
                )
                if image_path.parent != config.path.resolve().parent:
                    logger.warning(
                        "Recommended to place config '%s' and image %r "
                        "in the same folder.",
                        config.path.name,
                        image_path.name,
                    )

                if not image_path.is_file():
                    logger.error(
                        "Image file '%s' missing (config: '%s')",
                        image_path.name,
                        config.path.name,
                    )
                    failed_configs.append(config)
                    continue

                config_data["image_path"] = str(image_path)
                self.load_from_dict(config_data)
                loaded_image_paths.add(image_path.absolute())
                resolved_id = str(config_data.get("id") or config.path.stem)
                kind: Literal["image", "spritesheet"] = (
                    "spritesheet"
                    if config_data.get("type") == "spritesheet"
                    else "image"
                )
                eng_prop = TextureProperty.from_dict(
                    config_data.get("texture") or {},
                    default=self._texture_default,
                )
                self._configs[resolved_id] = AssetEntry(
                    image_path=image_path,
                    config_path=config.path,
                    type=kind,
                    texture=texture_params_from_property(eng_prop),
                    name=str(config_data.get("name") or resolved_id),
                )
            except Exception as error:
                logger.error(
                    "Failed to process config '%s': %s", config.path.name, error
                )
                failed_configs.append(config)

        return loaded_image_paths, failed_configs

    def _load_scan_images(
        self,
        images: list[ScanEntry],
        *,
        loaded_image_paths: set[Path],
    ) -> int:
        standalone_count = 0
        for image in images:
            if (
                not image.path.is_file()
                or image.path.absolute() in loaded_image_paths
                or not image.is_image
            ):
                continue
            try:
                self.load_asset(image.relative)
                resolved_id = image.path.stem
                self._configs[resolved_id] = AssetEntry(
                    image_path=image.path.resolve(),
                    config_path=None,
                    type="image",
                    texture=texture_params_from_property(self._texture_default),
                    name=resolved_id,
                )
                standalone_count += 1
            except Exception as error:
                logger.error("Failed to process image '%s': %s", image.path.name, error)
        return standalone_count

    def get_asset_id_by_path(self, scan: ScanEntry) -> str | None:
        try:
            resolved_scan = scan.path.resolve()
        except OSError:
            resolved_scan = scan.path
        for asset_id, config in self._configs.items():
            if (
                scan.suffix == ".json"
                and config.config_path is not None
                and config.config_path.resolve() == resolved_scan
            ) or (
                scan.suffix in limits.IMAGE_EXTENSIONS
                and config.image_path is not None
                and config.image_path.resolve() == resolved_scan
            ):
                return asset_id
        return None

    def is_asset_id_exists(self, asset_id: str) -> bool:
        return asset_id in self._textures

    def list_texture_ids(self) -> list[str]:
        result = [
            asset_id
            for asset_id in self._textures
            if asset_id not in self._sheet_regions
        ]
        result.sort()
        return result

    def get_texture_sheet_id(self, asset_id: str) -> str | None:
        return self._region_sheets.get(asset_id)
