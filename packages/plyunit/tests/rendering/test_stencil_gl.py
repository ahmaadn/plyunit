"""Stencil masking tests targeting ``plyunit.rendering.stencil`` and ``plyunit.utils.ffi``."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

import plyunit.rendering.stencil as stencil_mod
from plyunit.utils import ffi


@pytest.fixture
def gl_env(monkeypatch: pytest.MonkeyPatch):
    """Isolate stencil state, FFI lookup, and raylib batch flushes."""
    calls: list[tuple] = []
    depth_on = [1]

    def make_fn(name: str):
        def _fn(*args: object) -> object:
            calls.append((name, args))
            if name == "glIsEnabled":
                return depth_on[0]
            return None

        return _fn

    funcs = {
        "glEnable": make_fn("glEnable"),
        "glDisable": make_fn("glDisable"),
        "glIsEnabled": make_fn("glIsEnabled"),
        "glClear": make_fn("glClear"),
        "glClearStencil": make_fn("glClearStencil"),
        "glStencilFunc": make_fn("glStencilFunc"),
        "glStencilOp": make_fn("glStencilOp"),
        "glStencilMask": make_fn("glStencilMask"),
        "glColorMask": make_fn("glColorMask"),
    }

    monkeypatch.setattr(ffi, "_gl_funcs", dict(funcs))
    monkeypatch.setattr(ffi, "get_gl_func", lambda name, sig: funcs[name])
    monkeypatch.setattr(
        stencil_mod.rl,
        "rlDrawRenderBatchActive",
        lambda: calls.append(("flush", ())),
        raising=False,
    )
    stencil_mod.reset_stencil()
    try:
        yield calls, depth_on, funcs
    finally:
        stencil_mod.reset_stencil()


def test_init_stencil_is_idempotent_and_reports_availability(
    gl_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, _, funcs = gl_env
    resolved: list[str] = []

    def tracking_get(name: str, sig: str):
        resolved.append(name)
        return funcs[name]

    monkeypatch.setattr(ffi, "get_gl_func", tracking_get)
    assert stencil_mod.is_stencil_available() is False
    assert stencil_mod.init_stencil() is True
    assert stencil_mod.is_stencil_available() is True
    count = len(resolved)
    assert count == 9
    assert stencil_mod.init_stencil() is True
    assert len(resolved) == count


def test_init_stencil_failure_resets_gl_funcs(
    gl_env, monkeypatch: pytest.MonkeyPatch
) -> None:
    reset_calls: list[str] = []

    def fail_get(name: str, sig: str):
        raise RuntimeError(f"missing {name}")

    monkeypatch.setattr(ffi, "get_gl_func", fail_get)
    monkeypatch.setattr(ffi, "reset_gl_funcs", lambda: reset_calls.append("reset"))

    assert stencil_mod.init_stencil() is False
    assert stencil_mod.is_stencil_available() is False
    assert reset_calls == ["reset"]

    # Calling mask ops when unavailable safely no-ops without flushing.
    calls, _, _ = gl_env
    stencil_mod.begin_stencil_mask()
    stencil_mod.end_stencil_mask()
    stencil_mod.end_stencil_mode()
    assert stencil_mod.is_stencil_active() is False
    assert calls == []


def test_stencil_mask_cycle(gl_env) -> None:
    calls, _, _ = gl_env
    stencil_mod.begin_stencil_mask()
    assert stencil_mod.is_stencil_available() is True
    assert stencil_mod.is_stencil_active() is True
    assert any(c == ("flush", ()) for c in calls)
    assert any(c == ("glEnable", (stencil_mod.GL_STENCIL_TEST,)) for c in calls)
    assert any(c == ("glColorMask", (0, 0, 0, 0)) for c in calls)

    stencil_mod.end_stencil_mask()
    assert any(
        c[0] == "glStencilFunc" and c[1][0] == stencil_mod.GL_EQUAL for c in calls
    )
    assert any(c == ("glColorMask", (1, 1, 1, 1)) for c in calls)

    stencil_mod.end_stencil_mode()
    assert stencil_mod.is_stencil_active() is False
    assert any(c == ("glDisable", (stencil_mod.GL_STENCIL_TEST,)) for c in calls)
    assert sum(1 for c in calls if c == ("flush", ())) == 3


def test_stencil_mask_inverse(gl_env) -> None:
    calls, _, _ = gl_env
    stencil_mod.begin_stencil_mask()
    stencil_mod.end_stencil_mask_inverse()
    assert any(
        c[0] == "glStencilFunc" and c[1][0] == stencil_mod.GL_NOTEQUAL for c in calls
    )
    stencil_mod.end_stencil_mode()
    assert stencil_mod.is_stencil_active() is False


def test_stencil_restores_depth_only_when_previously_enabled(gl_env) -> None:
    calls, depth_on, _ = gl_env
    depth_on[0] = 1
    stencil_mod.begin_stencil_mask()
    assert any(c == ("glDisable", (stencil_mod.GL_DEPTH_TEST,)) for c in calls)
    stencil_mod.end_stencil_mode()
    assert any(c == ("glEnable", (stencil_mod.GL_DEPTH_TEST,)) for c in calls)

    calls.clear()
    depth_on[0] = 0
    stencil_mod.begin_stencil_mask()
    assert not any(c == ("glDisable", (stencil_mod.GL_DEPTH_TEST,)) for c in calls)
    stencil_mod.end_stencil_mode()
    assert not any(c == ("glEnable", (stencil_mod.GL_DEPTH_TEST,)) for c in calls)


def test_gl_ffi_reset_and_has(monkeypatch: pytest.MonkeyPatch) -> None:
    ffi.reset_gl_funcs()
    assert ffi.has_gl_func("glEnable") is False
    fake = object()
    monkeypatch.setattr(ffi.rl, "rlGetProcAddress", lambda n: fake, raising=False)
    monkeypatch.setattr(
        ffi.rl,
        "ffi",
        SimpleNamespace(
            NULL=None,
            cast=lambda s, a: 1234 if s == "uintptr_t" else lambda *x: None,
        ),
        raising=False,
    )
    ffi.get_gl_func("glEnable", "void(*)(unsigned int)")
    assert ffi.has_gl_func("glEnable") is True
    ffi.reset_gl_funcs()
    assert ffi.has_gl_func("glEnable") is False
