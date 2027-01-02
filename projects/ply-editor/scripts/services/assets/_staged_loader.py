"""Single-thread background CPU image decoder with bounded queue backpressure."""

from __future__ import annotations

import json
import logging
import queue
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from plyunit import Image
from plyunit.services.assets import TextureProperty
from plyunit.utils import iter_region_rects
from plyunit.utils.io import load_disk
from scripts.core import limits
from scripts.core.models.scan_types import ScanEntry, ScanResult

__all__ = (
    "DecodedConfigAsset",
    "DecodedStandaloneAsset",
    "FailedConfigAsset",
    "FailedStandaloneAsset",
    "SkippedAsset",
    "StagedAssetItem",
    "StagedAssetLoader",
)

logger = logging.getLogger(__name__)

_TRANSPARENT: tuple[int, int, int, int] = (0, 0, 0, 0)


@dataclass(slots=True)
class DecodedConfigAsset:
    """CPU-decoded image/spritesheet asset backed by a JSON config."""

    entry: ScanEntry
    image_path: Path
    asset_id: str
    kind: Literal["image", "spritesheet"]
    name: str
    prop: TextureProperty
    regions: list[tuple[str, tuple[float, float, float, float]]]
    image: Image


@dataclass(slots=True)
class DecodedStandaloneAsset:
    """CPU-decoded standalone image asset with no JSON config."""

    entry: ScanEntry
    image_path: Path
    asset_id: str
    prop: TextureProperty
    image: Image


@dataclass(slots=True)
class FailedConfigAsset:
    """Config JSON that failed validation or CPU decode."""

    entry: ScanEntry
    error: str


@dataclass(slots=True)
class FailedStandaloneAsset:
    """Standalone image that failed CPU decode."""

    entry: ScanEntry
    error: str


@dataclass(slots=True)
class SkippedAsset:
    """Standalone image skipped because a config already claimed its file."""

    entry: ScanEntry


StagedAssetItem = (
    DecodedConfigAsset
    | DecodedStandaloneAsset
    | FailedConfigAsset
    | FailedStandaloneAsset
    | SkippedAsset
)


def _resolve_config_image_path(
    image_ref: str, config_path: Path, base_dir: Path
) -> Path:
    raw = Path(image_ref)
    if raw.is_absolute():
        return raw.resolve()
    config_dir = config_path.resolve().parent
    candidates = (
        (config_dir / raw).resolve(),
        (config_dir / raw.name).resolve(),
        (base_dir.resolve() / raw).resolve(),
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


def _validate_region_bounds(
    regions: list[tuple[str, tuple[float, float, float, float]]],
    width: int,
    height: int,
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
            raise ValueError(f"Region '{region_id}' is outside the image pixel bounds")


def _decode_and_prepare(
    image_path: Path,
    base_dir: Path,
    prop: TextureProperty,
    *,
    regions: list[tuple[str, tuple[float, float, float, float]]] | None = None,
) -> Image:
    with load_disk(image_path, base_dir=base_dir) as data:
        image = Image.from_memory(data, image_path.suffix.lower())
    del data
    try:
        if not image.is_valid():
            raise ValueError(f"Failed to decode image '{image_path.name}'")
        if regions:
            _validate_region_bounds(regions, image.width, image.height)
        image.apply_filters(replace_color=(prop.color_key, _TRANSPARENT))
        if prop.premultiply_alpha:
            image.apply_alpha(premultiply=True)
        return image
    except BaseException:
        image.unload()
        raise


def _unload_item(item: StagedAssetItem) -> None:
    if isinstance(item, (DecodedConfigAsset, DecodedStandaloneAsset)):
        try:
            item.image.unload()
        except Exception:
            logger.warning(
                "Failed to unload cancelled CPU image '%s'",
                item.asset_id,
                exc_info=True,
            )


class StagedAssetLoader:
    """Decode project images on one daemon thread with bounded backpressure."""

    def __init__(
        self,
        *,
        base_dir: Path,
        scan: ScanResult,
        default_prop: TextureProperty,
        reason: str,
        queue_size: int = limits.ASSET_DECODE_QUEUE_MAX,
    ) -> None:
        self.base_dir: Path = base_dir.resolve()
        self.scan: ScanResult = scan
        self.reason: str = reason
        self._default_prop: TextureProperty = default_prop
        self._configs: tuple[ScanEntry, ...] = tuple(scan.image_configs)
        self._images: tuple[ScanEntry, ...] = tuple(scan.images)
        self.total: int = len(self._configs) + len(self._images)

        self._queue: queue.Queue[StagedAssetItem] = queue.Queue(
            maxsize=max(1, queue_size)
        )
        self._cancel = threading.Event()
        self._lock = threading.Lock()
        self._worker_done = False
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        thread = threading.Thread(
            target=self._run,
            name=f"ply-editor-assets-{self.base_dir.name or 'project'}",
            daemon=True,
        )
        self._thread = thread
        thread.start()

    @property
    def is_worker_done(self) -> bool:
        with self._lock:
            return self._worker_done

    @property
    def cancel_requested(self) -> bool:
        return self._cancel.is_set()

    def pop_nowait(self) -> StagedAssetItem | None:
        try:
            return self._queue.get_nowait()
        except queue.Empty:
            return None

    def cancel(
        self, *, wait: bool = False, timeout: float = limits.JOIN_TIMEOUT
    ) -> None:
        self._cancel.set()
        thread = self._thread
        if wait and thread is not None and thread.is_alive():
            thread.join(timeout=timeout)
            if thread.is_alive():
                logger.warning("Asset decode thread still running after %.1fs", timeout)
        if wait:
            self._thread = None
        self._drain_and_unload()

    def _drain_and_unload(self) -> None:
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                return
            _unload_item(item)

    def _emit(self, item: StagedAssetItem) -> bool:
        while not self._cancel.is_set():
            try:
                self._queue.put(item, timeout=0.05)
                return True
            except queue.Full:
                continue
        _unload_item(item)
        return False

    def _run(self) -> None:
        loaded_image_paths: set[Path] = set()
        try:
            for entry in self._configs:
                if self._cancel.is_set():
                    return
                item = self._process_config(entry, loaded_image_paths)
                if not self._emit(item):
                    return

            for entry in self._images:
                if self._cancel.is_set():
                    return
                item = self._process_standalone(entry, loaded_image_paths)
                if not self._emit(item):
                    return
        finally:
            with self._lock:
                self._worker_done = True
            if self._cancel.is_set():
                self._drain_and_unload()

    def _process_config(
        self, entry: ScanEntry, loaded_image_paths: set[Path]
    ) -> StagedAssetItem:
        try:
            config_data = json.loads(entry.path.read_text(encoding="utf-8"))
            if not isinstance(config_data, dict) or not config_data.get("image_path"):
                logger.debug("image_path is required in config: '%s'", entry.path)
                return FailedConfigAsset(entry=entry, error="missing image_path")

            image_path = _resolve_config_image_path(
                str(config_data["image_path"]), entry.path, self.base_dir
            )
            if image_path.parent != entry.path.resolve().parent:
                logger.warning(
                    "Recommended to place config '%s' and image %r in the same folder.",
                    entry.path.name,
                    image_path.name,
                )

            if not image_path.is_file():
                logger.error(
                    "Image file '%s' missing (config: '%s')",
                    image_path.name,
                    entry.path.name,
                )
                return FailedConfigAsset(
                    entry=entry,
                    error=f"Image file '{image_path.name}' missing",
                )

            resolved_id = str(config_data.get("id") or entry.path.stem).strip()
            if not resolved_id:
                raise ValueError("Asset ID cannot be empty")

            raw_kind = config_data.get("type", "image")
            if raw_kind not in ("image", "spritesheet"):
                raise ValueError(f"Unknown asset config type: {raw_kind!r}")
            kind: Literal["image", "spritesheet"] = (
                "spritesheet" if raw_kind == "spritesheet" else "image"
            )
            regions: list[tuple[str, tuple[float, float, float, float]]] = (
                list(iter_region_rects(config_data.get("regions", {})))
                if kind == "spritesheet"
                else []
            )
            for region_id, _ in regions:
                if region_id == resolved_id:
                    raise ValueError("A spritesheet region cannot use its sheet ID")

            prop = TextureProperty.from_dict(
                config_data.get("texture") or {},
                default=self._default_prop,
            )
            image = _decode_and_prepare(
                image_path, self.base_dir, prop, regions=regions
            )
            loaded_image_paths.add(image_path.resolve())
            return DecodedConfigAsset(
                entry=entry,
                image_path=image_path.resolve(),
                asset_id=resolved_id,
                kind=kind,
                name=str(config_data.get("name") or resolved_id),
                prop=prop,
                regions=regions,
                image=image,
            )
        except Exception as error:
            logger.error("Failed to process config '%s': %s", entry.path.name, error)
            return FailedConfigAsset(entry=entry, error=str(error))

    def _process_standalone(
        self, entry: ScanEntry, loaded_image_paths: set[Path]
    ) -> StagedAssetItem:
        try:
            resolved_path = entry.path.resolve()
        except OSError:
            resolved_path = entry.path
        if (
            not entry.is_image
            or not entry.path.is_file()
            or resolved_path in loaded_image_paths
        ):
            return SkippedAsset(entry=entry)
        try:
            resolved_id = entry.path.stem
            if not resolved_id.strip():
                raise ValueError("Asset ID cannot be empty")
            image = _decode_and_prepare(
                resolved_path, self.base_dir, self._default_prop
            )
            return DecodedStandaloneAsset(
                entry=entry,
                image_path=resolved_path,
                asset_id=resolved_id,
                prop=self._default_prop,
                image=image,
            )
        except Exception as error:
            logger.error("Failed to process image '%s': %s", entry.path.name, error)
            return FailedStandaloneAsset(entry=entry, error=str(error))
