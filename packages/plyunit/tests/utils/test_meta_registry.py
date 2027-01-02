"""Tests for centralized deterministic .meta.json registry and dev auto-sync."""

from __future__ import annotations

from pathlib import Path

import pytest

from plyunit.utils.exceptions import (
    AssetNotFoundError,
    DuplicateAssetError,
    MetaRegistryError,
)
from plyunit.utils.meta_registry import META_FILENAME, MetaRegistry


def test_meta_sync_deterministic_relink_duplicate_and_prune(tmp_path: Path) -> None:
    root = tmp_path / "assets"
    (root / "sprites").mkdir(parents=True)
    (root / "sprites" / "hero.png").write_bytes(b"HERO")
    (root / "sprites" / "copy.png").write_bytes(b"HERO")
    (root / "audio.wav").write_bytes(b"WAVDATA")

    reg = MetaRegistry.load_from_folder(root)
    report1 = reg.sync_folder(root, write=True)
    assert len(report1.added) == 3
    assert report1.wrote is True
    assert report1.duplicate_hash_groups == (("sprites/copy.png", "sprites/hero.png"),)
    meta_path = root / META_FILENAME
    first_text = meta_path.read_text(encoding="utf-8")

    # Second sync produces zero diff.
    reg2 = MetaRegistry.load_from_folder(root)
    report2 = reg2.sync_folder(root, write=True)
    assert report2.wrote is False
    assert meta_path.read_text(encoding="utf-8") == first_text

    # Move audio.wav -> sfx/hit.wav: UID is preserved.
    audio_entry = reg2.lookup_path("audio.wav")
    assert audio_entry is not None
    (root / "sfx").mkdir()
    (root / "audio.wav").rename(root / "sfx" / "hit.wav")
    report3 = reg2.sync_folder(root, write=True)
    assert report3.relinked == ((audio_entry.uid, "audio.wav", "sfx/hit.wav"),)
    assert reg2.resolve_uid(audio_entry.uid).path == "sfx/hit.wav"

    # Missing file warns and stays tracked until explicitly pruned.
    (root / "sfx" / "hit.wav").unlink()
    report4 = reg2.sync_folder(root, write=True)
    assert report4.missing == ("sfx/hit.wav",)
    assert reg2.resolve_uid(audio_entry.uid).missing is True
    pruned = reg2.prune_missing()
    assert [e.uid for e in pruned] == [audio_entry.uid]
    with pytest.raises(AssetNotFoundError):
        reg2.resolve_uid(audio_entry.uid)


def test_meta_ambiguous_hash_does_not_guess_relink(tmp_path: Path) -> None:
    root = tmp_path / "assets"
    root.mkdir()
    (root / "a.bin").write_bytes(b"SAME")
    (root / "b.bin").write_bytes(b"SAME")
    reg = MetaRegistry()
    reg.sync_folder(root)
    old_a = reg.lookup_path("a.bin")
    assert old_a is not None
    (root / "a.bin").unlink()
    (root / "b.bin").unlink()
    (root / "c.bin").write_bytes(b"SAME")
    report = reg.sync_folder(root)
    assert report.relinked == ()
    assert set(report.missing) == {"a.bin", "b.bin"}
    assert report.added == ("c.bin",)


def test_meta_rejects_duplicate_json_keys_and_domain_id_conflicts() -> None:
    h0 = "0" * 64
    h1 = "1" * 64
    dup_key = (
        '{"version": 1, "entries": {'
        f'"a1": {{"path": "a.png", "content_hash": "{h0}", "domain": null, "asset_id": null}},'
        f'"a1": {{"path": "b.png", "content_hash": "{h1}", "domain": null, "asset_id": null}}'
        "}}"
    )
    with pytest.raises(MetaRegistryError, match="Duplicate JSON key"):
        MetaRegistry.from_json_text(dup_key)

    dup_domain_id = (
        '{"version": 1, "entries": {'
        f'"a1": {{"path": "a.png", "content_hash": "{h0}", "domain": "texture", "asset_id": "ui/Btn"}},'
        f'"b2": {{"path": "b.png", "content_hash": "{h1}", "domain": "texture", "asset_id": "ui/btn"}}'
        "}}"
    )
    with pytest.raises(DuplicateAssetError):
        MetaRegistry.from_json_text(dup_domain_id)
