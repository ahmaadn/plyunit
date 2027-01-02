"""Tests for PLYP v2 .meta.json validation, dangling refs, and CLI meta commands."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from click.testing import CliRunner

from plyunit_build.cli import main as build_cli
from plyunit_build.exceptions import BuildError
from plyunit_build.meta import audit_assets_dir, prune_meta_dir, sync_meta_dir
from plyunit_build.packer import pack_directory


def test_pack_rejects_missing_meta_entry_and_dangling_image_ref(tmp_path: Path) -> None:
    assets = tmp_path / "data"
    assets.mkdir()
    (assets / "hero.png").write_bytes(b"\x89PNG-hero")
    sync_meta_dir(assets)

    (assets / "hero.png").unlink()
    with pytest.raises(BuildError, match="missing file"):
        pack_directory(assets, tmp_path / "out.pak")

    (assets / "hero.png").write_bytes(b"\x89PNG-hero")
    (assets / "bad.json").write_text(
        json.dumps({"id": "bad", "image_path": "missing.png"}),
        encoding="utf-8",
    )
    sync_meta_dir(assets)
    with pytest.raises(BuildError, match="Dangling asset reference"):
        pack_directory(assets, tmp_path / "out.pak")


def test_meta_duplicate_json_key_and_uid_fail_fast(tmp_path: Path) -> None:
    assets = tmp_path / "data"
    assets.mkdir()
    (assets / "a.png").write_bytes(b"aaa")
    (assets / "b.png").write_bytes(b"bbb")
    (assets / ".meta.json").write_text(
        '{"version": 1, "entries": {'
        '"abc1": {"path": "a.png", "content_hash": "' + "0" * 64 + '", "domain": null, "asset_id": null},'
        '"abc1": {"path": "b.png", "content_hash": "' + "1" * 64 + '", "domain": null, "asset_id": null}'
        "}}",
        encoding="utf-8",
    )
    with pytest.raises(BuildError, match="Duplicate JSON key"):
        pack_directory(assets, tmp_path / "dup.pak")


def test_meta_sync_relink_prune_and_cli_audit(tmp_path: Path) -> None:
    assets = tmp_path / "data"
    (assets / "sprites").mkdir(parents=True)
    (assets / "sprites" / "hero.png").write_bytes(b"hero-bytes")
    (assets / "sprites" / "dup.png").write_bytes(b"hero-bytes")
    (assets / "other.png").write_bytes(b"other-bytes")

    entries, wrote, added, relinked = sync_meta_dir(assets)
    assert wrote is True
    assert added == 3
    assert relinked == 0
    other_uid = next(u for u, e in entries.items() if e["path"] == "other.png")

    # Second sync is deterministic no-op.
    _, wrote2, added2, relinked2 = sync_meta_dir(assets)
    assert (wrote2, added2, relinked2) == (False, 0, 0)

    # Rename other.png -> moved.png: preserves UID.
    (assets / "other.png").rename(assets / "moved.png")
    entries3, wrote3, added3, relinked3 = sync_meta_dir(assets)
    assert wrote3 is True
    assert added3 == 0
    assert relinked3 == 1
    assert entries3[other_uid]["path"] == "moved.png"

    # Delete moved.png: audit fails until pruned.
    (assets / "moved.png").unlink()
    report = audit_assets_dir(assets)
    assert report.missing_paths == ("moved.png",)
    assert report.duplicate_hash_groups == (("sprites/dup.png", "sprites/hero.png"),)

    runner = CliRunner()
    res = runner.invoke(build_cli, ["meta", "audit", str(assets)])
    assert res.exit_code != 0
    assert "moved.png" in res.output

    removed = prune_meta_dir(assets)
    assert removed == ("moved.png",)
    res_ok = runner.invoke(build_cli, ["meta", "audit", str(assets)])
    assert res_ok.exit_code == 0
    assert "Duplicate content groups: 1" in res_ok.output
