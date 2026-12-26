"""Unit tests for the shared CFFI/OpenGL helper module ``plyunit.utils.ffi``."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from plyunit.utils import ffi


@pytest.fixture(autouse=True)
def reset_gl_cache():
    """Keep the cached GL function table isolated across tests."""
    ffi.reset_gl_funcs()
    yield
    ffi.reset_gl_funcs()


def test_ptr_returns_addressof_or_falls_back_on_non_cdata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sentinel = object()
    addressof = MagicMock(return_value=sentinel)
    monkeypatch.setattr(ffi, "rl", SimpleNamespace(ffi=SimpleNamespace(addressof=addressof)))
    value = SimpleNamespace(x=1)
    assert ffi.ptr(value) is sentinel
    addressof.assert_called_once_with(value)

    addressof.side_effect = TypeError("already pointer")
    assert ffi.ptr(value) is value

    addressof.side_effect = AttributeError("no ffi attr")
    assert ffi.ptr(value) is value


def test_is_null_detects_none_and_cffi_null(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    null_sentinel = object()
    monkeypatch.setattr(ffi, "rl", SimpleNamespace(ffi=SimpleNamespace(NULL=null_sentinel)))
    assert ffi.is_null(None) is True
    assert ffi.is_null(null_sentinel) is True
    assert ffi.is_null(0) is False
    assert ffi.is_null(object()) is False


def test_ctype_of_and_address_of(monkeypatch: pytest.MonkeyPatch) -> None:
    ctype_sentinel = object()
    typeof = MagicMock(return_value=ctype_sentinel)
    cast = MagicMock(return_value=0xDEADBEEF)
    monkeypatch.setattr(
        ffi, "rl", SimpleNamespace(ffi=SimpleNamespace(typeof=typeof, cast=cast))
    )

    obj = object()
    assert ffi.ctype_of(obj) is ctype_sentinel
    typeof.assert_called_once_with(obj)

    assert ffi.address_of(obj) == 0xDEADBEEF
    cast.assert_called_once_with("uintptr_t", obj)

    typeof.side_effect = TypeError("not cdata")
    with pytest.raises(TypeError, match="not cdata"):
        ffi.ctype_of(123)


def test_to_int_handles_python_int_and_signed_or_unsigned_cdata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cast = MagicMock(side_effect=lambda ctype, val: (1 << 64) - 1 if ctype == "uint64_t" else -1)
    monkeypatch.setattr(ffi, "rl", SimpleNamespace(ffi=SimpleNamespace(cast=cast)))

    assert ffi.to_int(42) == 42
    cast.assert_not_called()

    cdata = object()
    assert ffi.to_int(cdata) == -1
    cast.assert_called_with("int64_t", cdata)

    assert ffi.to_int(cdata, unsigned=True) == (1 << 64) - 1
    cast.assert_called_with("uint64_t", cdata)


def test_proc_address_and_get_gl_func_fallback_and_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    glfw_sym = object()
    monkeypatch.setattr(
        ffi,
        "rl",
        SimpleNamespace(
            rlGetProcAddress=lambda name: 0,
            glfwGetProcAddress=lambda name: glfw_sym,
            ffi=SimpleNamespace(
                NULL=None,
                cast=lambda sig, val: (
                    4096 if sig == "uintptr_t" else (lambda *a: (sig, val, a))
                ),
            ),
        ),
    )

    assert ffi.proc_address("glDrawElements") == 4096
    fn = ffi.get_gl_func("glDrawElements", "void(*)()")
    assert ffi.has_gl_func("glDrawElements") is True
    assert ffi.get_gl_func("glDrawElements", "void(*)()") is fn
    assert fn(1, 2) == ("void(*)()", 4096, (1, 2))

    ffi.reset_gl_funcs()
    assert ffi.has_gl_func("glDrawElements") is False


def test_proc_address_raises_when_all_loaders_fail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        ffi,
        "rl",
        SimpleNamespace(
            rlGetProcAddress=MagicMock(side_effect=RuntimeError("unavailable")),
            glfwGetProcAddress=lambda name: None,
            ffi=SimpleNamespace(NULL=None),
        ),
    )

    with pytest.raises(RuntimeError, match="glMissing"):
        ffi.proc_address("glMissing")


def test_new_uint_and_float_buffers(monkeypatch: pytest.MonkeyPatch) -> None:
    new_mock = MagicMock(side_effect=lambda decl, init: (decl, init))
    monkeypatch.setattr(ffi, "rl", SimpleNamespace(ffi=SimpleNamespace(new=new_mock)))

    assert ffi.new_uint_buffer(2) == ("unsigned int[2]", None)
    assert ffi.new_uint_buffer(3, (10, 20, 30)) == ("unsigned int[3]", [10, 20, 30])
    assert ffi.new_float_buffer((1.0, 2.5)) == ("float[2]", [1.0, 2.5])


def test_get_gl_integer_resets_scratch_buffer_and_reads_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    scratch = [999]
    monkeypatch.setattr(ffi, "_scratch_int", scratch)

    observed_before_write: list[int] = []

    def fake_gl_get_integerv(param: int, out: list[int]) -> None:
        observed_before_write.append(out[0])
        if param == 0x1234:
            out[0] = 42

    monkeypatch.setattr(ffi, "get_gl_func", lambda name, sig: fake_gl_get_integerv)

    # No-op driver write must read 0 (not stale 999) because scratch resets before call.
    assert ffi.get_gl_integer(0x0001) == 0
    assert observed_before_write == [0]

    assert ffi.get_gl_integer(0x1234) == 42
    # Next no-op call must not observe the previous 42.
    assert ffi.get_gl_integer(0x0001) == 0


def test_copy_to_native_zero_copy_and_non_contiguous_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    memmove = MagicMock()
    monkeypatch.setattr(ffi, "rl", SimpleNamespace(ffi=SimpleNamespace(memmove=memmove)))
    dst = object()

    raw_bytes = b"abcd"
    ffi.copy_to_native(dst, raw_bytes, 4)
    assert memmove.call_args.args[0] is dst
    assert memmove.call_args.args[1] is raw_bytes
    assert memmove.call_args.args[2] == 4

    raw_ba = bytearray(b"efgh")
    ffi.copy_to_native(dst, raw_ba, 4)
    assert memmove.call_args.args[1] is raw_ba

    contig_mv = memoryview(b"ijkl")
    ffi.copy_to_native(dst, contig_mv, 4)
    assert memmove.call_args.args[1] is contig_mv

    strided_mv = memoryview(b"abcdefgh")[::2]
    assert strided_mv.c_contiguous is False
    ffi.copy_to_native(dst, strided_mv, 4)
    copied = memmove.call_args.args[1]
    assert isinstance(copied, bytes)
    assert copied == b"aceg"

    # Non-memoryview 3D uint8 Buffer (contiguous and strided), e.g. NumPy (H, W, 4).
    from plyunit.native import load_buffer

    nb = load_buffer().NativeBuffer
    nb_buf = nb.from_sequence("u8", [1, 2, 3, 4])
    ffi.copy_to_native(dst, nb_buf, 4)
    assert memmove.call_args.args[2] == 4

    captured: list[bytes] = []
    memmove.side_effect = lambda _dst, src, size: captured.append(bytes(src)[:size])

    class _Buf3D:
        def __init__(self, mv: memoryview) -> None:
            self._mv = mv

        def __buffer__(self, flags: int) -> memoryview:
            return self._mv

    mv_3d = memoryview(bytearray(range(16))).cast("B", shape=(2, 2, 4))
    ffi.copy_to_native(dst, _Buf3D(mv_3d), 16)
    assert captured[-1] == bytes(range(16))

    mv_3d_strided = memoryview(bytearray(range(16))).cast("B", shape=(4, 1, 4))[::2]
    expected_3d = mv_3d_strided.tobytes()
    assert mv_3d_strided.c_contiguous is False
    ffi.copy_to_native(dst, _Buf3D(mv_3d_strided), 8)
    assert captured[-1] == expected_3d
    assert len(captured[-1]) == 8
