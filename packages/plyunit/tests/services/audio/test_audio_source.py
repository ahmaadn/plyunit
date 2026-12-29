"""AudioSource playback and ownership tests using NodeUnit and UnitRegistry ``@Audio``."""

from __future__ import annotations

import importlib
from unittest.mock import MagicMock

import pytest

from plyunit.services.audio.components import AudioSource
from plyunit.core.units.node_unit import NodeUnit
from plyunit.core.units.unit_registry import NoResultFound, UnitRegistry
from plyunit.services.audio import Audio, VoiceId


def _make_unit(audio_service: Audio | None = None) -> NodeUnit:
    """Create a node with an isolated registry and mutable world transform.

    Args:
        audio_service: Optional audio service registered as ``@Audio``.

    Returns:
        A node-shaped component owner.
    """
    registry = UnitRegistry()
    if audio_service is not None:
        registry.register(audio_service)
    unit = NodeUnit(name="AudioOwner")
    unit.global_units = registry
    unit.transform.set_position(10.0, 20.0)
    unit.transform.recalc_world(None)
    return unit


def _audio() -> MagicMock:
    """Create a mock constrained to the canonical Audio service surface.

    Returns:
        An active audio service mock with deterministic playback tokens.
    """
    audio = MagicMock(spec=Audio)
    audio.name = "Audio"
    audio.tags = {"service", "audio"}
    audio.is_unique = True
    audio.singleton_kind = "none"
    audio.active = True
    audio.play_sound.return_value = VoiceId(1)
    audio.play_sound_at.return_value = VoiceId(7)
    audio.play_music.return_value = 5
    audio.is_voice_playing.return_value = True
    audio.owns_music.return_value = True
    return audio


def test_music_spatial_raises() -> None:
    """Music streams reject positional sound playback options."""
    with pytest.raises(ValueError, match="spatial"):
        AudioSource("bgm", kind="music", spatial=True)


def test_unknown_kind_raises() -> None:
    """Unknown asset kinds fail during component construction."""
    with pytest.raises(ValueError, match="kind"):
        AudioSource("noise", kind="noise")


def test_auto_play_sound() -> None:
    """Automatic start forwards per-instance values to the audio port."""
    audio = _audio()
    source = AudioSource("jump", auto_play=True, volume=0.8)
    source.unit = _make_unit(audio)
    source.on_start()
    audio.play_sound.assert_called_once_with("jump", volume=0.8, pitch=1.0)


def test_manual_source_does_not_auto_play() -> None:
    """The start hook is inert unless automatic playback is requested."""
    audio = _audio()
    source = AudioSource("jump")
    source.unit = _make_unit(audio)
    source.on_start()
    audio.play_sound.assert_not_called()


def test_spatial_play_and_update() -> None:
    """Spatial sources track their node's current 2D world position."""
    audio = _audio()
    unit = _make_unit(audio)
    source = AudioSource("jump", spatial=True)
    source.unit = unit
    source.play()
    audio.play_sound_at.assert_called_once_with(
        "jump", 10.0, 20.0, volume=1.0, pitch=1.0, track=True
    )
    unit.transform.set_position(30.0, 40.0)
    unit.transform.recalc_world(None)
    source.update(0.016)
    audio.set_voice_position.assert_called_once_with(VoiceId(7), 30.0, 40.0)
    audio.is_voice_playing.assert_called_once_with(VoiceId(7))


def test_destroy_stops_voice_once() -> None:
    """Destroy releases the owned voice and leaves no replay token."""
    audio = _audio()
    source = AudioSource("jump")
    source.unit = _make_unit(audio)
    source.play()
    source.on_destroy()
    source.stop()
    audio.stop_voice.assert_called_once_with(VoiceId(1))
    assert source._voice_id is None


def test_music_ownership_on_destroy() -> None:
    """Music destruction stops only the generation issued to this source."""
    audio = _audio()
    source = AudioSource("bgm", kind="music", loop=True)
    source.unit = _make_unit(audio)
    source.play()
    audio.play_music.assert_called_once_with("bgm", loop=True, volume=1.0)
    source.on_destroy()
    audio.owns_music.assert_called_once_with(5, "bgm")
    audio.stop_music.assert_called_once()
    assert source._music_generation is None


def test_missing_service_raises() -> None:
    """Playback requires a registered ``@Audio`` service."""
    source = AudioSource("jump")
    source.unit = _make_unit()
    with pytest.raises(NoResultFound, match="@Audio"):
        source.play()


def test_unattached_source_has_actionable_error() -> None:
    """Unattached playback reports the node requirement rather than AttributeError."""
    source = AudioSource("jump")
    with pytest.raises(RuntimeError, match="attached"):
        source.play()
    source.stop()
    source.pause()
    source.resume()


@pytest.mark.parametrize("spatial", [False, True])
def test_loop_sfx_retriggers(spatial: bool) -> None:
    """Both direct and spatial loops restart after their voice completes."""
    audio = _audio()
    playback = audio.play_sound_at if spatial else audio.play_sound
    playback.side_effect = [VoiceId(1), VoiceId(2)]
    audio.is_voice_playing.return_value = False
    source = AudioSource("jump", spatial=spatial, loop=True)
    source.unit = _make_unit(audio)
    source.play()
    source.update(0.016)
    assert playback.call_count == 2
    assert source._voice_id == VoiceId(2)
    audio.stop_voice.assert_not_called()


def test_loop_does_not_restart_after_explicit_stop() -> None:
    """Stopped looping sources remain stopped on later updates."""
    audio = _audio()
    source = AudioSource("jump", spatial=True, loop=True)
    source.unit = _make_unit(audio)
    source.play()
    source.stop()
    source.update(0.016)
    audio.play_sound_at.assert_called_once()


def test_inactive_owner_clears_loop_without_restarting() -> None:
    """Device teardown cannot make looping components create new native playback."""
    audio = _audio()
    source = AudioSource("jump", loop=True)
    source.unit = _make_unit(audio)
    source.play()
    audio.active = False
    source.update(0.016)
    assert source._voice_id is None
    audio.play_sound.assert_called_once()
    audio.is_voice_playing.assert_not_called()


def test_unique_audio_lookup_uses_primary_and_promotes_fallback() -> None:
    """``@Audio`` resolves the primary registered service and promotes on removal."""
    audio, other = _audio(), _audio()
    unit = _make_unit(audio)
    unit.global_units.register(other)
    source = AudioSource("jump")
    source.unit = unit

    source.play()
    audio.play_sound.assert_called_once_with("jump", volume=1.0, pitch=1.0)
    other.play_sound.assert_not_called()

    unit.global_units.unregister(audio)
    source.play()
    other.play_sound.assert_called_once_with("jump", volume=1.0, pitch=1.0)


def test_pause_resume_music() -> None:
    """Pause and resume use this component's original music generation."""
    audio = _audio()
    source = AudioSource("bgm", kind="music")
    source.unit = _make_unit(audio)
    source.play()
    source.pause()
    source.resume()
    audio.pause_music.assert_called_once()
    audio.resume_music.assert_called_once()
    assert audio.owns_music.call_args_list == [((5, "bgm"),), ((5, "bgm"),)]


def test_pause_resume_sound_noop() -> None:
    """Sound sources never invoke music-stream controls."""
    audio = _audio()
    source = AudioSource("jump")
    source.unit = _make_unit(audio)
    source.play()
    source.pause()
    source.resume()
    audio.pause_music.assert_not_called()
    audio.resume_music.assert_not_called()


def test_replay_stops_previous_voice() -> None:
    """Replaying a source releases its existing voice first."""
    audio = _audio()
    audio.play_sound.side_effect = [VoiceId(1), VoiceId(2)]
    source = AudioSource("jump")
    source.unit = _make_unit(audio)
    source.play()
    source.play()
    audio.stop_voice.assert_called_once_with(VoiceId(1))
    assert source._voice_id == VoiceId(2)


def test_update_disabled() -> None:
    """Disabled components neither query playback nor move a tracked voice."""
    audio = _audio()
    source = AudioSource("jump", spatial=True)
    source.unit = _make_unit(audio)
    source.play()
    source.enabled = False
    source.update(0.016)
    audio.is_voice_playing.assert_not_called()
    audio.set_voice_position.assert_not_called()


def test_stop_without_service_clears_tokens() -> None:
    """Cleanup is safe for an unplayed or partially initialized component."""
    source = AudioSource("jump")
    source.unit = _make_unit()
    source._voice_id = VoiceId(1)
    source._music_generation = 3
    source._music_id = "bgm"
    source.stop()
    assert source._voice_id is None
    assert source._music_generation is None
    assert source._music_id is None


@pytest.mark.parametrize("spatial", [False, True])
def test_finished_one_shot_clears_id(spatial: bool) -> None:
    """Completed direct and spatial one-shots relinquish their local token."""
    audio = _audio()
    audio.is_voice_playing.return_value = False
    source = AudioSource("jump", spatial=spatial)
    source.unit = _make_unit(audio)
    source.play()
    source.update(0.016)
    assert source._voice_id is None
    assert source._playback_audio is None


def test_stale_music_cannot_control_new_owner() -> None:
    """A displaced source cannot stop, pause, or resume another generation."""
    audio = _audio()
    source = AudioSource("bgm", kind="music")
    source.unit = _make_unit(audio)
    source.play()
    audio.owns_music.return_value = False
    source.pause()
    source.resume()
    source.stop()
    audio.pause_music.assert_not_called()
    audio.resume_music.assert_not_called()
    audio.stop_music.assert_not_called()


def test_registry_replacement_does_not_steal_voice_token() -> None:
    """Cleanup uses the issuing service even after replacing ``@Audio``."""
    original, replacement = _audio(), _audio()
    unit = _make_unit(original)
    source = AudioSource("jump")
    source.unit = unit
    source.play()
    unit.global_units.unregister(original)
    unit.global_units.register(replacement)
    source.stop()
    original.stop_voice.assert_called_once_with(VoiceId(1))
    replacement.stop_voice.assert_not_called()


def test_registry_replacement_does_not_steal_music_generation() -> None:
    """Music controls remain bound to the issuing service, not a new registry owner."""
    original, replacement = _audio(), _audio()
    unit = _make_unit(original)
    source = AudioSource("bgm", kind="music")
    source.unit = unit
    source.play()
    unit.global_units.unregister(original)
    unit.global_units.register(replacement)
    source.pause()
    source.resume()
    source.stop()
    original.pause_music.assert_called_once()
    original.resume_music.assert_called_once()
    original.stop_music.assert_called_once()
    replacement.owns_music.assert_not_called()
    replacement.stop_music.assert_not_called()


def test_cleanup_failure_still_clears_source_state() -> None:
    """An adapter error cannot leave a component holding a stale token."""
    audio = _audio()
    audio.stop_voice.side_effect = RuntimeError("stop failed")
    source = AudioSource("jump")
    source.unit = _make_unit(audio)
    source.play()
    with pytest.raises(RuntimeError, match="stop failed"):
        source.stop()
    assert source._voice_id is None
    assert source._playback_audio is None


def test_audio_subclass_uses_real_registry(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Discover an Audio subclass registered in a live UnitRegistry."""
    registry = UnitRegistry()
    monkeypatch.setattr(
        importlib.import_module("plyunit.core.units.unit"), "units", registry
    )
    contract = _audio()

    class CustomAudio(Audio):
        def __init__(self) -> None:
            super().__init__(
                assets_path="assets",
                max_voices=16,
                spatial_min_distance=50.0,
                spatial_max_distance=500.0,
                spatial_rolloff=1.0,
            )
            self._active = True

        def play_sound(
            self,
            sound_id: str,
            *,
            volume: float = 1.0,
            pitch: float = 1.0,
            pan: float = 0.5,
        ) -> VoiceId:
            return contract.play_sound(sound_id, volume=volume, pitch=pitch)

        def stop_voice(self, voice_id: VoiceId) -> None:
            contract.stop_voice(voice_id)

    service = CustomAudio()
    unit = _make_unit()
    unit.global_units = registry
    source = AudioSource("jump")
    source.unit = unit
    source.play()
    contract.play_sound.assert_called_once_with("jump", volume=1.0, pitch=1.0)
    registry.unregister(service)
    source.stop()
    contract.stop_voice.assert_called_once_with(VoiceId(1))
