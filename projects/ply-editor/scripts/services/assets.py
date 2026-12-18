from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import plyunit
from plyunit import Image
from plyunit.services.assets import TextureProperty
from plyunit.utils import read_json
from scripts import constants as const

if TYPE_CHECKING:
    from plyunit import Texture2D
    from scripts.services.scan import ScanEntry, ScanResult


__all__ = ("Assets",)


logger = logging.getLogger(__name__)


@dataclass(slots=True)
class AssetEntry:
    """Editor metadata record for a loaded image or spritesheet asset."""

    image_path: Path
    config_path: Path | None
    type: Literal["image", "spritesheet"]
    texture: TextureProperty
    name: str


class Assets(plyunit.Assets):
    """Asset index fed by project scans."""

    def __init__(
        self,
        asset_base_path: Path = Path("./data"),
    ) -> None:
        """Initialize the asset manager.

        Args:
            asset_base_path: Base path (relative or absolute) to the folder
                where all assets live.
        """
        super().__init__(asset_base_path)

        self.root: Path | None = None
        self.assets_root_rel: Path | None = None
        self._configs: dict[str, AssetEntry] = {}

    def set_assets_root(self, assets_root: str) -> bool:
        """Pindahkan basis asset id ke sub-folder lain.

        ``assets_root`` diserap menjadi path absolut saat konstruksi, jadi
        mengubah nilainya di config saja tidak cukup — index harus dihitung
        ulang agar asset id tetap konsisten.

        Args:
            assets_root: Sub-path relatif terhadap root project.

        Returns:
            True bila nilainya benar-benar berubah.
        """
        if self.root is None:
            return False

        resolved = (self.root / assets_root).resolve()
        if resolved == self.assets_root_rel:
            return False
        self.assets_root_rel = resolved
        self.set_assets_path(assets_root)
        return True

    def clear_all(self) -> None:
        """Clear all loaded textures and editor metadata."""
        super().clear_all()
        self._configs.clear()

    def unload_asset(self, asset_id: str) -> None:
        """Unload an asset and remove its editor metadata."""
        super().unload_asset(asset_id)
        self._configs.pop(asset_id, None)

    def get_config_for(self, asset_id: str) -> AssetEntry | None:
        """Return the editor metadata record for ``asset_id``, or ``None``."""
        return self._configs.get(asset_id)

    def reload_asset_texture(
        self, asset_id: str, texture: TextureProperty
    ) -> Texture2D:
        """Reload an asset's GPU texture with updated ``TextureProperty`` settings.

        The new GPU texture is decoded, prepared, and uploaded before the old
        GPU texture is unloaded, so failures leave the existing asset intact.
        """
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

        prop = replace(texture)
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

        entry.texture = replace(prop)
        logger.info("Reloaded texture for asset '%s'", asset_id)
        return new_root

    def load_asset_preview_image(self, asset_id: str) -> Image:
        """Decode an asset's source image into an owned CPU image for preview."""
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
        texture: TextureProperty | None = None,
    ) -> Texture2D:
        """Build an uncached preview ``Texture2D`` from a decoded CPU ``image``."""
        self._check_asset_id(asset_id)
        if not image.is_valid():
            raise ValueError(f"Image for preview '{asset_id}' is invalid")
        prop = (
            replace(texture) if texture is not None else replace(self._texture_default)
        )
        self._check_texture_params(prop)
        copy = image.copy()
        return self._texture_from_owned_image(
            copy, asset_id, prop, source=f"preview:{asset_id}"
        )

    def update_preview_params(
        self, preview: Texture2D, texture: TextureProperty
    ) -> Texture2D:
        """Update sampler state (filter/wrap) on an existing preview texture."""
        prop = replace(texture)
        self._apply_texture_params(preview.raw_texture, prop)
        return replace(preview, metadata=prop)

    def unload_preview_texture(self, preview: Texture2D | None) -> None:
        """Release a preview texture created by :meth:`create_preview_texture`."""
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
        """Return the region texture IDs for an asset, or ``None``.

        Args:
            asset_id: The asset identifier.

        Returns:
            set of region IDs, or ``None`` when the asset has no
            regions.
        """
        return self._sheet_regions.get(asset_id)

    def get_regions(self, asset_id: str) -> list[Texture2D]:
        """Return the region texture handles for an asset.

        Args:
            asset_id: The asset identifier.

        Returns:
            List of region texture handles; empty list when none
            are found.
        """
        if asset_id not in self._sheet_regions:
            return []
        ids = self.get_spritesheet_regions(asset_id)
        return [self._textures[rid] for rid in ids if rid in self._textures]

    def load_from_scan(self, scan: ScanResult) -> None:
        """Load every asset from a project scan result.

        Image configs are processed first (images referenced by a
        config are not loaded again as standalone assets). Configs that
        fail to load are moved back to ``json_files`` so they still
        appear in the file tree.

        Args:
            scan: Result of :func:`~scripts.services.scan.scan_project`.
        """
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

        logger.info(
            "Folder berhasil diproses (%d aset config, %d gambar standalone)",
            len(loaded_image_paths),
            standalone_count,
        )

    def _resolve_config_image_path(self, image_path: str, config_path: Path) -> Path:
        """Resolve a config's ``image_path``, preferring sidecars.
        The engine restricts config images to ``_asset_base_path`` and
        therefore rejects legitimate sidecars (e.g. a config at
        ``data/tile/tileset.json`` pointing at ``tile/tileset.png``).
        Since the editor sets the base path to the project root and the
        scan is already limited to the project tree, the candidate
        order here is:

        1. The path as-is, when absolute.
        2. Relative to the config's folder (full sidecar).
        3. The file name next to the config (name-only sidecar).
        4. Relative to the base path (legacy configs).

        Args:
            image_path: ``image_path`` value from the config JSON.
            config_path: Path of the config JSON file.

        Returns:
            The first candidate that exists on disk; when none exists,
            the first sidecar candidate (so the error message points
            somewhere sensible).
        """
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
        """Load every image config; collect what succeeded and what did not.

        Args:
            image_config: Image-config scan entries.

        Returns:
            Tuple ``(loaded_image_paths, failed_configs)`` — absolute
            image paths loaded via configs, and config entries that
            must be demoted back to plain JSON files.
        """
        failed_configs: list[ScanEntry] = []
        loaded_image_paths: set[Path] = set()
        for config in image_config:
            try:
                config_data = read_json(str(config.path))

                if "image_path" not in config_data or not config_data["image_path"]:
                    logger.debug(f"image_path is required in config : '{config.path}'")
                    failed_configs.append(config)
                    continue

                config_data["config_path"] = config.path
                image_path = self._resolve_config_image_path(
                    str(config_data["image_path"]), config.path
                )
                if image_path.parent != config.path.resolve().parent:
                    logger.warning(
                        f"Disarankan file config '{config.path.name}' dan gambar "
                        f"{image_path.name!r} berada di folder yang sama."
                    )

                if not image_path.is_file():
                    logger.error(
                        f"File gambar '{image_path.name}' "
                        f"tidak ada (config: '{config.path.name}')"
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
                self._configs[resolved_id] = AssetEntry(
                    image_path=image_path,
                    config_path=config.path,
                    type=kind,
                    texture=TextureProperty.from_dict(
                        config_data.get("texture") or {},
                        default=self._texture_default,
                    ),
                    name=str(config_data.get("name") or resolved_id),
                )
                logger.debug(
                    f"Config diproses: {config.path.stem} (gambar: {image_path.name})"
                )

            except Exception as error:
                logger.error(f"Gagal memproses config '{config.path.name}': {error}")
                failed_configs.append(config)

        return loaded_image_paths, failed_configs

    def _load_scan_images(
        self,
        images: list[ScanEntry],
        *,
        loaded_image_paths: set[Path],
    ) -> int:
        """Load standalone images (those not used by a config).

        Args:
            images: All images found by the scan.
            loaded_image_paths: Absolute paths of images already loaded
                via a config.

        Returns:
            The number of standalone images loaded.
        """
        standalone_count = 0

        for image in images:
            if (
                not image.path.is_file()
                or image.path.absolute() in loaded_image_paths
                or not image.is_image
            ):
                continue

            try:
                logger.debug(f"Memproses gambar standalone: {image.path.stem}")
                self.load_asset(image.relative)
                resolved_id = image.path.stem
                self._configs[resolved_id] = AssetEntry(
                    image_path=image.path.resolve(),
                    config_path=None,
                    type="image",
                    texture=replace(self._texture_default),
                    name=resolved_id,
                )
                standalone_count += 1

            except Exception as error:
                logger.error(f"Gagal memproses gambar '{image.path.name}': {error}")

        if standalone_count > 0:
            logger.info(f"{standalone_count} gambar standalone dimuat")

        return standalone_count

    def get_asset_id_by_path(self, scan: ScanEntry) -> str | None:
        """Return the asset id owning a scan entry, if any.

        Args:
            scan: A file found by the scan.

        Returns:
            The asset id when the file is a config or a known image of
            some asset; ``None`` otherwise.
        """
        for asset_id, config in self._configs.items():
            if (scan.suffix == ".json" and config.config_path == scan.path) or (
                scan.suffix in const.IMAGE_EXTENSIONS and config.image_path == scan.path
            ):
                return asset_id
        return None

    def is_asset_id_exists(self, asset_id: str) -> bool:
        return asset_id in self._textures

    def list_texture_ids(self) -> list[str]:
        """Return all usable texture IDs (standalone images and spritesheet regions)."""
        result: list[str] = []
        for asset_id in self._textures:
            if asset_id in self._sheet_regions:
                # Skip root spritesheet container when it has named regions;
                # individual regions are listed below.
                continue
            result.append(asset_id)
        result.sort()
        return result

    def get_texture_sheet_id(self, asset_id: str) -> str | None:
        """Return the owning spritesheet ID for ``asset_id``, or ``None``."""
        return self._region_sheets.get(asset_id)
