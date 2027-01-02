"""``Audio`` — raylib audio service: SFX, music, buses, and 2D spatial voices."""

from __future__ import annotations

import contextlib
import logging
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import TYPE_CHECKING, Any, cast

import raylib as rl

from plyunit.core.schema_config import AudioConfig
from plyunit.core.units.service_unit import ServiceUnit
from plyunit.services.audio._spatial import compute_spatial
from plyunit.services.audio._types import VoiceId
from plyunit.services.audio.handles import Music, Sound
from plyunit.utils.exceptions import DuplicateAssetError
from plyunit.utils.io import is_file, read_bytes_with_hash, read_json, resolve_asset_uri
from plyunit.utils.math import clamp, finite_float
from plyunit.utils.resource_store import ResourceStore
from plyunit.utils.text import bstr
from plyunit.utils.vfs_uri import (
    ASSET_SCHEME,
    default_asset_id_from_path,
    is_asset_uri,
    normalize_rel_posix_path,
)

if TYPE_CHECKING:
    from plyunit.core.app import App
    from plyunit.core.units.node_unit import NodeUnit

logger = logging.getLogger(__name__)

__all__ = ("Audio",)


@dataclass(slots=True, eq=False)
class _Sound:
    """Own a sound's shared sample buffer and its loading defaults."""

    raw: rl.Sound
    source: str
    default_volume: float = 1.0
    group: str | None = None
    _released: bool = field(default=False, init=False, repr=False)

    def release(self, *, device_ready: bool) -> bool:
        if self._released:
            return True
        if device_ready:
            try:
                rl.UnloadSound(self.raw)
            except Exception:
                logger.warning("Failed to unload sound %s", self.source, exc_info=True)
                return False
        self._released = True
        return True


@dataclass(slots=True, eq=False)
class _Music:
    """Own a music decoder and retain its encoded buffer until after unload."""

    raw: rl.Music
    source: str
    default_volume: float = 1.0
    default_loop: bool = True
    group: str | None = None
    buffer: bytes | None = field(default=None, repr=False)
    _released: bool = field(default=False, init=False, repr=False)

    def stop(self) -> None:
        try:
            rl.StopMusicStream(self.raw)
        except Exception:
            logger.debug("Failed to stop music %s", self.source, exc_info=True)

    def release(self, *, device_ready: bool) -> bool:
        if self._released:
            return True
        if device_ready:
            try:
                rl.UnloadMusicStream(self.raw)
            except Exception:
                logger.warning("Failed to unload music %s", self.source, exc_info=True)
                return False
        self._released = True
        self.buffer = None
        return True


@dataclass(slots=True, eq=False)
class _Voice:
    """Own an independent alias, never its source sound's shared samples."""

    voice_id: VoiceId
    voice_raw: rl.Sound
    sound_id: str
    instance_volume: float
    pitch: float
    pan: float
    attenuation: float = 1.0
    tracked: bool = False
    x: float = 0.0
    y: float = 0.0
    _released: bool = field(default=False, init=False, repr=False)

    def release(self, *, device_ready: bool) -> bool:
        if self._released:
            return True
        if not device_ready:
            self._released = True
            return True
        try:
            rl.StopSound(self.voice_raw)
        except Exception:
            logger.debug("Failed to stop voice %s", self.voice_id, exc_info=True)
        try:
            rl.UnloadSoundAlias(self.voice_raw)
        except Exception:
            logger.warning("Failed to unload voice %s", self.voice_id, exc_info=True)
            return False
        self._released = True
        return True


def clamp_volume(volume: float) -> float:
    """Return a finite volume clamped to ``[0.0, 1.0]``."""
    return clamp(finite_float(volume, "volume"), 0.0, 1.0)


def _native_pan(pan: float) -> float:
    """Translate public left-to-right pan to the installed raylib version."""
    if int(rl.RAYLIB_VERSION_MAJOR) >= 6:  # pyrefly: ignore [missing-attribute]
        return 2.0 * pan - 1.0
    return 1.0 - pan


def _resolve_bank_entry_uri(epath: str, base_rel: str, bank_rel: str) -> str:
    if is_asset_uri(epath):
        return epath
    bank_dir = PurePosixPath(bank_rel).parent
    joined = (
        PurePosixPath(base_rel) / epath
        if base_rel not in ("", ".")
        else PurePosixPath(epath)
    )
    if str(bank_dir) not in ("", ".") and not base_rel.startswith("/"):
        candidate = normalize_rel_posix_path((bank_dir / joined).as_posix())
        if is_file(f"{ASSET_SCHEME}{candidate}"):
            return f"{ASSET_SCHEME}{candidate}"
    return f"{ASSET_SCHEME}{normalize_rel_posix_path(joined.as_posix())}"


class Audio(ServiceUnit):
    """Host audio service using strict ``vfs://``/``uid://`` URIs and thin handles."""

    def __init__(
        self,
        *,
        max_voices: int,
        spatial_min_distance: float,
        spatial_max_distance: float,
        spatial_rolloff: float,
        master_volume: float = 1.0,
        sfx_volume: float = 1.0,
        music_volume: float = 1.0,
    ) -> None:
        self._master_volume = clamp_volume(master_volume)
        self._sfx_volume = clamp_volume(sfx_volume)
        self._music_volume = clamp_volume(music_volume)
        if isinstance(max_voices, bool) or not isinstance(max_voices, int):
            raise ValueError("max_voices must be a positive integer")
        if max_voices <= 0:
            raise ValueError("max_voices must be a positive integer")
        self._max_voices = max_voices

        self._sounds: ResourceStore[_Sound, Sound] = ResourceStore("sound")
        self._music: ResourceStore[_Music, Music] = ResourceStore("music")
        self._pending_resources: list[_Sound | _Music] = []
        self._voices: dict[VoiceId, _Voice] = {}
        self._voice_order: list[VoiceId] = []
        self._next_voice_id = 1

        self._listener: tuple[float, float] = (0.0, 0.0)
        self._listener_node: NodeUnit | None = None
        self._active_music_id: str | None = None
        self._active_music_instance_volume = 1.0
        self._music_generation = 0
        self._music_paused = False

        self._app: App | None = None
        self._active = False
        self._owns_device = False
        self.set_spatial_params(
            spatial_min_distance, spatial_max_distance, spatial_rolloff
        )
        super().__init__(name="Audio", tags={"service", "audio"})

    @classmethod
    def from_config(cls, cfg: AudioConfig) -> Audio:
        cfg.validate()
        return cls(
            master_volume=cfg.master_volume,
            sfx_volume=cfg.sfx_volume,
            music_volume=cfg.music_volume,
            max_voices=cfg.max_voices,
            spatial_min_distance=cfg.spatial_min_distance,
            spatial_max_distance=cfg.spatial_max_distance,
            spatial_rolloff=cfg.spatial_rolloff,
        )

    @property
    def active(self) -> bool:
        if not self._active:
            return False
        if rl.IsAudioDeviceReady():
            return True
        self._active = False
        self._owns_device = False
        self.clear_all()
        logger.warning("Audio device lost; discarded its resource handles")
        return False

    def on_attach(self, app: App) -> None:
        if self._app is not None and self._app is not app:
            raise RuntimeError("Audio is already attached to another app")
        if self._app is app and self.active:
            return
        self._app = app
        try:
            if not rl.IsAudioDeviceReady():
                self._owns_device = True
                rl.InitAudioDevice()
            self._active = rl.IsAudioDeviceReady()
            if not self._active:
                self._owns_device = False
                logger.warning("Audio device is not ready after initialization")
                return
            rl.SetMasterVolume(self._master_volume)
            app.on_start_frame.connect(self._on_start_frame)
        except Exception:
            logger.exception("Audio device initialization failed")
            with contextlib.suppress(Exception):
                app.on_start_frame.disconnect(self._on_start_frame)
            if self._owns_device:
                with contextlib.suppress(Exception):
                    if rl.IsAudioDeviceReady():
                        rl.CloseAudioDevice()
            self._owns_device = False
            self._active = False

    def on_detach(self, app: App) -> None:
        if self._app is not app:
            return
        with contextlib.suppress(Exception):
            app.on_start_frame.disconnect(self._on_start_frame)
        self.clear_listener_follow()
        try:
            self.clear_all()
        finally:
            if self._owns_device and rl.IsAudioDeviceReady():
                try:
                    rl.CloseAudioDevice()
                except Exception:
                    logger.exception("Audio device close failed")
            self._active = False
            self._owns_device = False
            if not rl.IsAudioDeviceReady():
                self.clear_all()
            self._app = None

    def _on_start_frame(self) -> None:
        if not self.active:
            return
        entry = self._active_music_entry()
        if entry is not None and not self._music_paused:
            rl.UpdateMusicStream(entry.raw)
            if not rl.IsMusicStreamPlaying(entry.raw):
                self.stop_music()
        self._prune_finished_voices()
        self._refresh_tracked_voices()
        self._release_pending_resources()

    def _require_active(self) -> None:
        if not self.active:
            raise RuntimeError("Audio is not active (device not ready)")

    @property
    def master_volume(self) -> float:
        return self._master_volume

    @property
    def sfx_volume(self) -> float:
        return self._sfx_volume

    @property
    def music_volume(self) -> float:
        return self._music_volume

    def set_master_volume(self, volume: float) -> None:
        self._master_volume = clamp_volume(volume)
        if self.active:
            rl.SetMasterVolume(self._master_volume)

    def set_sfx_volume(self, volume: float) -> None:
        self._sfx_volume = clamp_volume(volume)
        if not self.active:
            return
        self._prune_finished_voices()
        for rec in self._voices.values():
            if rec.tracked:
                self._apply_spatial(rec)
            else:
                rl.SetSoundVolume(
                    rec.voice_raw,
                    self._sfx_gain(rec.instance_volume, rec.attenuation),
                )

    def set_music_volume(self, volume: float) -> None:
        self._music_volume = clamp_volume(volume)
        self._reapply_music_volume()

    def _sfx_gain(self, instance: float, attenuation: float = 1.0) -> float:
        return max(0.0, min(1.0, self._sfx_volume * instance * attenuation))

    def _music_gain(self, instance: float) -> float:
        return max(0.0, min(1.0, self._music_volume * instance))

    def _reapply_music_volume(self) -> None:
        if not self.active or self._active_music_id is None:
            return
        entry = self._active_music_entry()
        if entry is not None:
            rl.SetMusicVolume(
                entry.raw, self._music_gain(self._active_music_instance_volume)
            )

    def set_listener(self, x: float | NodeUnit, y: float | None = None) -> None:
        if y is None:
            node = cast("NodeUnit", x)
            try:
                pos = node.transform.world.position
                position = (
                    finite_float(pos[0], "listener.x"),
                    finite_float(pos[1], "listener.y"),
                )
            except (AttributeError, IndexError, TypeError, ValueError) as exc:
                raise TypeError(
                    "set_listener(node) expects .transform.world.position; "
                    "use set_listener(x, y) for fixed coordinates"
                ) from exc
            self._listener = position
            self._listener_node = node
            self._refresh_tracked_voices()
            return

        position = (
            finite_float(cast("float", x), "listener.x"),
            finite_float(y, "listener.y"),
        )
        self._listener_node = None
        self._listener = position
        self._refresh_tracked_voices()

    def clear_listener_follow(self) -> None:
        self._listener = self.listener
        self._listener_node = None

    @property
    def listener(self) -> tuple[float, float]:
        if self._listener_node is not None:
            try:
                pos = self._listener_node.transform.world.position
                self._listener = (
                    finite_float(pos[0], "listener.x"),
                    finite_float(pos[1], "listener.y"),
                )
            except Exception:
                logger.debug("Listener node invalid; clearing follow", exc_info=True)
                self._listener_node = None
        return self._listener

    @property
    def listener_node(self) -> NodeUnit | None:
        return self._listener_node

    def set_spatial_params(
        self,
        min_distance: float,
        max_distance: float,
        rolloff: float = 1.0,
    ) -> None:
        min_distance = finite_float(min_distance, "spatial_min_distance")
        max_distance = finite_float(max_distance, "spatial_max_distance")
        rolloff = finite_float(rolloff, "spatial_rolloff")
        if min_distance < 0:
            raise ValueError("spatial_min_distance must be >= 0")
        if max_distance <= min_distance:
            raise ValueError("spatial_max_distance must be > spatial_min_distance")
        if rolloff <= 0:
            raise ValueError("spatial_rolloff must be > 0")
        self._spatial_min = min_distance
        self._spatial_max = max_distance
        self._spatial_rolloff = rolloff
        self._refresh_tracked_voices()

    def _apply_spatial(self, rec: _Voice) -> None:
        att, pan = compute_spatial(
            self.listener,
            (rec.x, rec.y),
            self._spatial_min,
            self._spatial_max,
            self._spatial_rolloff,
        )
        rec.attenuation = att
        rec.pan = pan
        rl.SetSoundVolume(rec.voice_raw, self._sfx_gain(rec.instance_volume, att))
        rl.SetSoundPan(rec.voice_raw, _native_pan(pan))

    def _refresh_tracked_voices(self) -> None:
        if not self.active:
            return
        _ = self.listener
        for rec in self._voices.values():
            if rec.tracked:
                self._apply_spatial(rec)

    def _dispose_sound_entry(self, entry: _Sound) -> None:
        if not entry.release(device_ready=self.active):
            self._pending_resources.append(entry)

    def _dispose_music_entry(self, entry: _Music) -> None:
        if not entry.release(device_ready=self.active):
            self._pending_resources.append(entry)

    def _resolve_sound_id(self, sound: str | Sound) -> str:
        if isinstance(sound, Sound):
            if not sound.is_valid or not self._sounds.is_handle_live(
                sound.asset_id, sound.generation
            ):
                raise ValueError(f"Sound handle '{sound.asset_id}' is invalid")
            return sound.asset_id
        if sound.startswith("uid://"):
            rel_path, _, uid = resolve_asset_uri(sound)
            if uid is not None:
                alias = self._sounds.find_alias_by_uid(uid)
                if alias is not None:
                    return alias
            return default_asset_id_from_path(rel_path)
        return sound

    def _resolve_music_id(self, music: str | Music) -> str:
        if isinstance(music, Music):
            if not music.is_valid or not self._music.is_handle_live(
                music.asset_id, music.generation
            ):
                raise ValueError(f"Music handle '{music.asset_id}' is invalid")
            return music.asset_id
        if music.startswith("uid://"):
            rel_path, _, uid = resolve_asset_uri(music)
            if uid is not None:
                alias = self._music.find_alias_by_uid(uid)
                if alias is not None:
                    return alias
            return default_asset_id_from_path(rel_path)
        return music

    def get_sound(self, asset_id: str) -> Sound:
        """Return the ``Sound`` handle registered for ``asset_id`` or ``uid://``."""
        return self._sounds.get(self._resolve_sound_id(asset_id))

    def get_music(self, asset_id: str) -> Music:
        """Return the ``Music`` handle registered for ``asset_id`` or ``uid://``."""
        return self._music.get(self._resolve_music_id(asset_id))

    def _stop_voices_for_sound(self, sound_id: str) -> None:
        to_stop = [vid for vid, rec in self._voices.items() if rec.sound_id == sound_id]
        for vid in to_stop:
            self.stop_voice(vid)

    def load_sound(
        self,
        uri: str,
        *,
        asset_id: str | None = None,
        default_volume: float = 1.0,
        group: str | None = None,
        replace: bool = False,
    ) -> Sound:
        """Load a sound via ``vfs://`` or ``uid://`` with dedup and refcounting."""
        self._require_active()
        rel_posix, _, uid = resolve_asset_uri(uri)
        if not is_file(uri):
            raise FileNotFoundError(f"Sound file not found: {uri}")
        default_volume = finite_float(default_volume, "default_volume")
        resolved_id = asset_id or default_asset_id_from_path(rel_posix)
        if not replace and self._sounds.has(resolved_id):
            raise DuplicateAssetError("sound", resolved_id)

        suffix = PurePosixPath(rel_posix).suffix.lower()
        data, content_hash = read_bytes_with_hash(uri)
        try:

            def _factory() -> _Sound:
                nonlocal data
                wave = rl.LoadWaveFromMemory(bstr(suffix), data, len(data))
                del data
                try:
                    raw = rl.LoadSoundFromWave(wave)
                finally:
                    rl.UnloadWave(wave)
                owner = _Sound(raw, uri, default_volume, group)
                try:
                    valid = rl.IsSoundValid(raw)
                except BaseException:
                    self._release_or_defer(owner)
                    raise
                if not valid:
                    self._release_or_defer(owner)
                    raise RuntimeError(f"Failed to load sound: {uri}")
                return owner

            def _dispose_old(entry: _Sound) -> None:
                self._stop_voices_for_sound(resolved_id)
                if any(rec.sound_id == resolved_id for rec in self._voices.values()):
                    logger.warning(
                        "Retaining sound %s until its aliases are released",
                        resolved_id,
                    )
                    self._pending_resources.append(entry)
                    return
                self._dispose_sound_entry(entry)

            previous = self._sounds.get_or_none(resolved_id) if replace else None
            handle = self._sounds.register(
                resolved_id,
                dedup_key=(f"hash:{content_hash}", ()),
                uid=uid,
                primary_path=rel_posix,
                factory=_factory,
                make_handle=lambda aid, h_uid, gen, entry: Sound(
                    asset_id=aid,
                    uid=h_uid,
                    generation=gen,
                    default_volume=default_volume,
                    group=group,
                ),
                dispose=_dispose_old if replace else self._dispose_sound_entry,
                replace=replace,
            )
            if previous is not None and previous is not handle:
                previous._valid = False
            return handle
        finally:
            with contextlib.suppress(UnboundLocalError):
                del data

    def load_music(
        self,
        uri: str,
        *,
        asset_id: str | None = None,
        default_volume: float = 1.0,
        default_loop: bool = True,
        group: str | None = None,
        replace: bool = False,
    ) -> Music:
        """Load a music stream via ``vfs://`` or ``uid://``, retaining its buffer."""
        self._require_active()
        rel_posix, _, uid = resolve_asset_uri(uri)
        if not is_file(uri):
            raise FileNotFoundError(f"Music file not found: {uri}")
        default_volume = finite_float(default_volume, "default_volume")
        resolved_id = asset_id or default_asset_id_from_path(rel_posix)
        if not replace and self._music.has(resolved_id):
            raise DuplicateAssetError("music", resolved_id)

        suffix = PurePosixPath(rel_posix).suffix.lower()
        buffer, content_hash = read_bytes_with_hash(uri)

        def _factory() -> _Music:
            raw = rl.LoadMusicStreamFromMemory(bstr(suffix), buffer, len(buffer))
            owner = _Music(raw, uri, default_volume, default_loop, group, buffer)
            try:
                valid = rl.IsMusicValid(raw)
            except BaseException:
                self._release_or_defer(owner)
                raise
            if not valid:
                self._release_or_defer(owner)
                raise RuntimeError(f"Failed to load music: {uri}")
            return owner

        def _dispose_old(entry: _Music) -> None:
            if self._active_music_id == resolved_id:
                self.stop_music()
            self._dispose_music_entry(entry)

        previous = self._music.get_or_none(resolved_id) if replace else None
        handle = self._music.register(
            resolved_id,
            dedup_key=(f"hash:{content_hash}", ()),
            uid=uid,
            primary_path=rel_posix,
            factory=_factory,
            make_handle=lambda aid, h_uid, gen, entry: Music(
                asset_id=aid,
                uid=h_uid,
                generation=gen,
                default_volume=default_volume,
                default_loop=default_loop,
                group=group,
            ),
            dispose=_dispose_old if replace else self._dispose_music_entry,
            replace=replace,
        )
        if previous is not None and previous is not handle:
            previous._valid = False
        return handle

    def unload_sound(self, sound: str | Sound) -> None:
        """Stop voices for this alias and decrement refcount; free at zero."""
        sid = (
            sound.asset_id
            if isinstance(sound, Sound)
            else self._resolve_sound_id(sound)
        )
        handle = self._sounds.get_or_none(sid)
        if handle is None:
            return
        self._stop_voices_for_sound(sid)
        if any(rec.sound_id == sid for rec in self._voices.values()):
            logger.warning("Retaining sound %s until its aliases are released", sid)
            return
        handle._valid = False
        self._sounds.unregister(sid, dispose=self._dispose_sound_entry)

    def unload_music(self, music: str | Music) -> None:
        """Stop if active and decrement refcount; unload & free buffer at zero."""
        mid = (
            music.asset_id
            if isinstance(music, Music)
            else self._resolve_music_id(music)
        )
        if self._active_music_id == mid:
            self.stop_music()
        handle = self._music.get_or_none(mid)
        if handle is None:
            return
        handle._valid = False
        self._music.unregister(mid, dispose=self._dispose_music_entry)

    def clear_all(self) -> None:
        """Release every voice and loaded asset without closing the device."""
        self.stop_all_sounds()
        self.stop_music()
        for sid in list(self._sounds.aliases):
            self.unload_sound(sid)
        for mid in list(self._music.aliases):
            self.unload_music(mid)
        self._release_pending_resources()

    def _release_or_defer(self, resource: _Sound | _Music) -> None:
        if not resource.release(device_ready=self.active):
            self._pending_resources.append(resource)

    def _release_pending_resources(self) -> None:
        self._pending_resources = [
            resource
            for resource in self._pending_resources
            if not resource.release(device_ready=self.active)
        ]

    def load_bank(self, uri: str, *, replace: bool = False) -> str:
        """Eagerly load a JSON sound bank from ``vfs://`` or ``uid://``."""
        self._require_active()
        bank_rel, _, _ = resolve_asset_uri(uri)
        if not is_file(uri):
            raise FileNotFoundError(f"Sound bank not found: {uri}")
        data = read_json(uri)
        bank_id = str(data.get("id") or default_asset_id_from_path(bank_rel))
        base_rel = str(data.get("base_path") or ".")
        seen: set[tuple[str, str]] = set()
        for item in data.get("entries") or []:
            eid = item.get("id")
            epath = item.get("path")
            if not eid or not epath:
                raise ValueError(f"Bank entry missing id/path in {uri}")
            kind = item.get("kind", "sound")
            pair = (kind, str(eid))
            if pair in seen:
                raise DuplicateAssetError(kind, str(eid), detail=f"in bank '{uri}'")
            seen.add(pair)
            self._load_bank_entry(item, base_rel, bank_rel, uri, replace=replace)
        return bank_id

    def _load_bank_entry(
        self,
        item: dict[str, Any],
        base_rel: str,
        bank_rel: str,
        bank_uri: str,
        *,
        replace: bool,
    ) -> None:
        eid = str(item["id"])
        epath = str(item["path"])
        kind = item.get("kind", "sound")
        vol = float(item.get("volume", 1.0))
        group = item.get("group")
        entry_uri = _resolve_bank_entry_uri(epath, base_rel, bank_rel)
        if kind == "music":
            self.load_music(
                entry_uri,
                asset_id=eid,
                default_volume=vol,
                default_loop=bool(item.get("loop", True)),
                group=group,
                replace=replace,
            )
        elif kind == "sound":
            self.load_sound(
                entry_uri,
                asset_id=eid,
                default_volume=vol,
                group=group,
                replace=replace,
            )
        else:
            raise ValueError(
                f"Unknown bank entry kind {kind!r} for {eid} in {bank_uri}"
            )

    def play_sound(
        self,
        sound: str | Sound,
        *,
        volume: float | None = None,
        pitch: float = 1.0,
        pan: float = 0.5,
    ) -> VoiceId:
        self._require_active()
        sound_id = self._resolve_sound_id(sound)
        handle = self._sounds.get(sound_id)
        entry = self._sounds.get_resource(sound_id)
        inst = finite_float(
            handle.default_volume if volume is None else volume, "volume"
        )
        pitch = finite_float(pitch, "pitch")
        if pitch <= 0:
            raise ValueError("pitch must be > 0")
        pan = clamp(finite_float(pan, "pan"), 0.0, 1.0)
        self._ensure_voice_slot()
        voice_raw = self._start_voice(entry, sound_id, self._sfx_gain(inst), pitch, pan)
        return self._register_voice(
            voice_raw,
            sound_id=sound_id,
            instance_volume=inst,
            pitch=pitch,
            pan=pan,
            tracked=False,
        )

    def play_sound_at(
        self,
        sound: str | Sound,
        x: float,
        y: float,
        *,
        volume: float | None = None,
        pitch: float = 1.0,
        track: bool = False,
    ) -> VoiceId:
        self._require_active()
        sound_id = self._resolve_sound_id(sound)
        handle = self._sounds.get(sound_id)
        entry = self._sounds.get_resource(sound_id)
        inst = finite_float(
            handle.default_volume if volume is None else volume, "volume"
        )
        pitch = finite_float(pitch, "pitch")
        if pitch <= 0:
            raise ValueError("pitch must be > 0")
        x = finite_float(x, "source.x")
        y = finite_float(y, "source.y")
        att, pan = compute_spatial(
            self.listener,
            (x, y),
            self._spatial_min,
            self._spatial_max,
            self._spatial_rolloff,
        )
        self._ensure_voice_slot()
        voice_raw = self._start_voice(
            entry, sound_id, self._sfx_gain(inst, att), pitch, pan
        )
        return self._register_voice(
            voice_raw,
            sound_id=sound_id,
            instance_volume=inst,
            pitch=pitch,
            pan=pan,
            attenuation=att,
            tracked=track,
            x=x,
            y=y,
        )

    def _start_voice(
        self, entry: _Sound, sound_id: str, volume: float, pitch: float, pan: float
    ) -> rl.Sound:
        voice = rl.LoadSoundAlias(entry.raw)
        owner = _Voice(VoiceId(0), voice, sound_id, volume, pitch, pan)
        try:
            if not rl.IsSoundValid(voice):
                raise RuntimeError("Failed to create sound alias")
            rl.SetSoundVolume(voice, volume)
            rl.SetSoundPitch(voice, pitch)
            rl.SetSoundPan(voice, _native_pan(pan))
            rl.PlaySound(voice)
        except BaseException:
            if not owner.release(device_ready=self.active):
                self._register_voice(
                    voice,
                    sound_id=sound_id,
                    instance_volume=volume,
                    pitch=pitch,
                    pan=pan,
                    tracked=False,
                )
            raise
        return voice

    def stop_voice(self, voice_id: VoiceId) -> None:
        rec = self._voices.get(voice_id)
        if rec is None or not rec.release(device_ready=self.active):
            return
        self._voices.pop(voice_id, None)
        with contextlib.suppress(ValueError):
            self._voice_order.remove(voice_id)

    def stop_all_sounds(self) -> None:
        for vid in list(self._voices):
            self.stop_voice(vid)

    def is_voice_playing(self, voice_id: VoiceId) -> bool:
        rec = self._voices.get(voice_id)
        if rec is None or not self.active:
            return False
        return rl.IsSoundPlaying(rec.voice_raw)

    def set_voice_position(self, voice_id: VoiceId, x: float, y: float) -> None:
        rec = self._voices.get(voice_id)
        if rec is None or not rec.tracked:
            return
        position = (finite_float(x, "source.x"), finite_float(y, "source.y"))
        rec.x, rec.y = position
        if self.active:
            self._apply_spatial(rec)

    def _register_voice(
        self,
        voice_raw: rl.Sound,
        *,
        sound_id: str,
        instance_volume: float,
        pitch: float,
        pan: float,
        tracked: bool,
        attenuation: float = 1.0,
        x: float = 0.0,
        y: float = 0.0,
    ) -> VoiceId:
        vid = VoiceId(self._next_voice_id)
        self._next_voice_id += 1
        self._voices[vid] = _Voice(
            voice_id=vid,
            voice_raw=voice_raw,
            sound_id=sound_id,
            instance_volume=instance_volume,
            pitch=pitch,
            pan=pan,
            attenuation=attenuation,
            tracked=tracked,
            x=x,
            y=y,
        )
        self._voice_order.append(vid)
        return vid

    def _ensure_voice_slot(self) -> None:
        self._prune_finished_voices()
        if len(self._voices) >= self._max_voices and self._voice_order:
            self.stop_voice(self._voice_order[0])
        if len(self._voices) >= self._max_voices:
            raise RuntimeError("Failed to release an audio voice slot")

    def _prune_finished_voices(self) -> None:
        if not self.active:
            return
        finished = [
            vid
            for vid, rec in self._voices.items()
            if not rl.IsSoundPlaying(rec.voice_raw)
        ]
        for vid in finished:
            self.stop_voice(vid)

    def play_music(
        self,
        music: str | Music,
        *,
        loop: bool | None = None,
        volume: float | None = None,
    ) -> int:
        self._require_active()
        music_id = self._resolve_music_id(music)
        if not self._music.has(music_id):
            raise KeyError(f"Unknown music id: {music_id}")
        handle = self._music.get(music_id)
        entry = self._music.get_resource(music_id)
        inst = finite_float(
            handle.default_volume if volume is None else volume, "volume"
        )
        if self._active_music_id is not None:
            self.stop_music()
        try:
            entry.raw.looping = handle.default_loop if loop is None else loop
            rl.SetMusicVolume(entry.raw, self._music_gain(inst))
            rl.PlayMusicStream(entry.raw)
        except BaseException:
            entry.stop()
            raise
        self._active_music_id = music_id
        self._active_music_instance_volume = inst
        self._music_paused = False
        self._music_generation += 1
        return self._music_generation

    def _active_music_entry(self) -> _Music | None:
        if self._active_music_id is None or not self._music.has(self._active_music_id):
            return None
        return self._music.get_resource(self._active_music_id)

    def stop_music(self) -> None:
        if self._active_music_id is None:
            return
        entry = self._active_music_entry()
        self._active_music_id = None
        self._active_music_instance_volume = 1.0
        self._music_paused = False
        self._music_generation += 1
        if entry is not None and self.active:
            entry.stop()

    def pause_music(self) -> None:
        entry = self._active_music_entry()
        if entry is not None and self.active and not self._music_paused:
            rl.PauseMusicStream(entry.raw)
            self._music_paused = True

    def resume_music(self) -> None:
        entry = self._active_music_entry()
        if entry is not None and self.active and self._music_paused:
            rl.ResumeMusicStream(entry.raw)
            self._music_paused = False

    def is_music_playing(self) -> bool:
        entry = self._active_music_entry()
        return (
            self.active
            and entry is not None
            and not self._music_paused
            and rl.IsMusicStreamPlaying(entry.raw)
        )

    @property
    def active_music_id(self) -> str | None:
        return self._active_music_id

    @property
    def music_generation(self) -> int:
        return self._music_generation

    def owns_music(self, generation: int, music_id: str | None = None) -> bool:
        if not self.active or generation != self._music_generation:
            return False
        if music_id is not None and self._active_music_id != music_id:
            return False
        return self._active_music_id is not None and (
            self._music_paused or self.is_music_playing()
        )
