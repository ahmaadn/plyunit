"""Tests for strict vfs:// / uid:// URI parsing, asset_id grammar, and Base36 UIDs."""

from __future__ import annotations

import hashlib

import pytest

from plyunit.utils.exceptions import InvalidAssetIDError, InvalidAssetURIError
from plyunit.utils.vfs_uri import (
    bare_uid,
    compute_content_hash,
    default_asset_id_from_path,
    format_uid,
    generate_uid,
    int_to_base36,
    is_asset_uri,
    normalize_rel_posix_path,
    parse_asset_uri,
    uid_to_int,
    validate_asset_id,
    validate_bare_uid,
)


def test_base36_uid_roundtrip_and_validation() -> None:
    assert int_to_base36(0) == "0"
    assert int_to_base36(35) == "z"
    assert int_to_base36(36) == "10"
    max_u64 = (1 << 64) - 1
    encoded = int_to_base36(max_u64)
    assert uid_to_int(encoded) == max_u64
    assert uid_to_int(format_uid(encoded)) == max_u64
    assert bare_uid(format_uid(encoded)) == encoded
    assert validate_bare_uid("a8f3k2m9p1") == "a8f3k2m9p1"

    u = generate_uid()
    validate_bare_uid(u)
    assert generate_uid({u}) != u

    for bad in ("", "01", "A1", "abc-1", "a" * 14, "zzzzzzzzzzzzz"):
        with pytest.raises(InvalidAssetURIError):
            validate_bare_uid(bad)
    with pytest.raises(InvalidAssetURIError):
        int_to_base36(-1)
    with pytest.raises(InvalidAssetURIError):
        int_to_base36(max_u64 + 1)
    with pytest.raises(InvalidAssetURIError):
        int_to_base36(True)  # type: ignore[arg-type]


def test_parse_asset_uri_valid_and_invalid() -> None:
    parsed = parse_asset_uri("vfs://sprites/hero.png")
    assert (parsed.scheme, parsed.path, parsed.sub_asset) == (
        "vfs",
        "sprites/hero.png",
        None,
    )
    sub = parse_asset_uri("vfs://sprites/hero.json#idle_0")
    assert (sub.scheme, sub.path, sub.sub_asset) == (
        "vfs",
        "sprites/hero.json",
        "idle_0",
    )
    uid_uri = parse_asset_uri("uid://a8f3k2m9p1#walk_1")
    assert (uid_uri.scheme, uid_uri.path, uid_uri.sub_asset) == (
        "uid",
        "a8f3k2m9p1",
        "walk_1",
    )
    assert is_asset_uri("vfs://a.png")
    assert is_asset_uri("uid://a1")
    assert not is_asset_uri("sprites/a.png")

    for bad in (
        "",
        "sprites/hero.png",
        "http://example.com/a.png",
        "vfs://",
        "vfs:///abs.png",
        "vfs://a\\b.png",
        "vfs://../evil.png",
        "vfs://a//b.png",
        "vfs://a b.png",
        "vfs://a.png#",
        "vfs://#sub",
        "vfs://a.png#b#c",
        "vfs://vfs://nested.png",
        "uid://BAD",
        "uid://00",
    ):
        with pytest.raises(InvalidAssetURIError):
            parse_asset_uri(bad)


def test_validate_asset_id_and_default_from_path() -> None:
    assert validate_asset_id("sprites/Player_01.v2") == ("sprites/Player_01.v2", None)
    assert validate_asset_id("sprites/hero#idle_0", allow_fragment=True) == (
        "sprites/hero",
        "idle_0",
    )
    assert default_asset_id_from_path("adaada/adaad/ada.png") == "adaada/adaad/ada"
    assert default_asset_id_from_path("hero") == "hero"

    for bad in (
        "",
        "vfs://a/b",
        "/leading",
        "trailing/",
        "a//b",
        "a\\b",
        "a b",
        "a/../b",
        "a/./b",
        "a#b",
        "a$b",
    ):
        with pytest.raises(InvalidAssetIDError):
            validate_asset_id(bad, allow_fragment=False)
    for bad_frag in ("a#", "#b", "a#b#c", "a#b c"):
        with pytest.raises(InvalidAssetIDError):
            validate_asset_id(bad_frag, allow_fragment=True)


def test_normalize_rel_posix_and_hash() -> None:
    assert normalize_rel_posix_path("a/b/c.png") == "a/b/c.png"
    with pytest.raises(InvalidAssetURIError):
        normalize_rel_posix_path("C:/abs.png")
    with pytest.raises(InvalidAssetURIError):
        normalize_rel_posix_path("a\x00b.png")
    assert compute_content_hash(b"hello") == hashlib.sha256(b"hello").hexdigest()
