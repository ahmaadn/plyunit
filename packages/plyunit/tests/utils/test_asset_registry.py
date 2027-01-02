"""Tests for generic AssetRegistry dedup, refcounting, fragments, and case checks."""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from plyunit.utils.asset_registry import AssetRegistry
from plyunit.utils.exceptions import AssetNotFoundError, DuplicateAssetError


@dataclass(slots=True)
class _FakeHandle:
    asset_id: str
    uid: str | None
    generation: int
    value: str


def test_registry_dedup_refcount_and_dispose_at_zero() -> None:
    reg: AssetRegistry[str, _FakeHandle] = AssetRegistry("texture")
    created: list[str] = []
    disposed: list[str] = []

    def make_factory(label: str):
        def _f() -> str:
            created.append(label)
            return label

        return _f

    h1 = reg.register(
        "sprites/a",
        dedup_key=("hash:abc", (("filter", 0),)),
        uid="u1",
        factory=make_factory("gpu_1"),
        make_handle=lambda aid, uid, gen, res: _FakeHandle(aid, uid, gen, res),
        dispose=disposed.append,
    )
    h2 = reg.register(
        "sprites/b",
        dedup_key=("hash:abc", (("filter", 0),)),
        uid="u2",
        factory=make_factory("gpu_2"),
        make_handle=lambda aid, uid, gen, res: _FakeHandle(aid, uid, gen, res),
        dispose=disposed.append,
    )
    # Different import params -> separate slot!
    h3 = reg.register(
        "sprites/c",
        dedup_key=("hash:abc", (("filter", 1),)),
        uid="u3",
        factory=make_factory("gpu_3"),
        make_handle=lambda aid, uid, gen, res: _FakeHandle(aid, uid, gen, res),
        dispose=disposed.append,
    )

    assert created == ["gpu_1", "gpu_3"]
    assert h1.value == h2.value == "gpu_1"
    assert h3.value == "gpu_3"
    assert reg.slot_count == 2
    assert reg.alias_refcount("sprites/a") == 2

    reg.unregister("sprites/a", dispose=disposed.append)
    assert disposed == []
    assert reg.alias_refcount("sprites/b") == 1
    assert reg.is_handle_live("sprites/b", h2.generation)

    reg.unregister("sprites/b", dispose=disposed.append)
    assert disposed == ["gpu_1"]
    assert reg.slot_count == 1

    reg.clear(dispose=disposed.append)
    assert disposed == ["gpu_1", "gpu_3"]


def test_registry_fail_fast_case_collision_and_disjoint_fragments() -> None:
    reg: AssetRegistry[str, _FakeHandle] = AssetRegistry("texture")
    disposed: list[str] = []

    root = reg.register(
        "sprites/Hero",
        dedup_key=None,
        uid=None,
        factory=lambda: "tex",
        make_handle=lambda aid, uid, gen, res: _FakeHandle(aid, uid, gen, res),
        dispose=disposed.append,
    )
    with pytest.raises(DuplicateAssetError):
        reg.register(
            "sprites/Hero",
            dedup_key=None,
            uid=None,
            factory=lambda: "tex2",
            make_handle=lambda aid, uid, gen, res: _FakeHandle(aid, uid, gen, res),
            dispose=disposed.append,
        )
    with pytest.raises(DuplicateAssetError, match="Case-conflicting"):
        reg.register(
            "sprites/hero",
            dedup_key=None,
            uid=None,
            factory=lambda: "tex3",
            make_handle=lambda aid, uid, gen, res: _FakeHandle(aid, uid, gen, res),
            dispose=disposed.append,
        )

    sub = _FakeHandle("sprites/Hero#idle_0", None, root.generation, "tex")
    reg.register_sub_asset("sprites/Hero", "idle_0", sub)
    assert reg.get("sprites/Hero#idle_0") is sub

    # Root asset named "idle_0" cannot overwrite or detach "sprites/Hero#idle_0".
    reg.register(
        "idle_0",
        dedup_key=None,
        uid=None,
        factory=lambda: "other",
        make_handle=lambda aid, uid, gen, res: _FakeHandle(aid, uid, gen, res),
        dispose=disposed.append,
    )
    assert reg.get("sprites/Hero#idle_0") is sub
    assert reg.get("idle_0").value == "other"

    with pytest.raises(AssetNotFoundError):
        reg.register_sub_asset("missing", "frame", sub)
    with pytest.raises(DuplicateAssetError):
        reg.register_sub_asset("sprites/Hero", "idle_0", sub)

    # replace=True bumps generation and drops old slot.
    replaced = reg.register(
        "sprites/Hero",
        dedup_key=None,
        uid=None,
        factory=lambda: "tex_new",
        make_handle=lambda aid, uid, gen, res: _FakeHandle(aid, uid, gen, res),
        dispose=disposed.append,
        replace=True,
    )
    assert replaced.generation > root.generation
    assert not reg.is_handle_live("sprites/Hero", root.generation)
    assert disposed == ["tex"]
