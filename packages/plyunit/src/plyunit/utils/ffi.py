from __future__ import annotations

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Protocol, TypeVar, cast

import raylib as rl

from plyunit.utils.text import bstr

if TYPE_CHECKING:
    # The native CFFI extension is installed but does not ship a type stub.
    from _cffi_backend import FFI  # pyrefly: ignore [missing-import, untyped-import]

    from plyunit.handler import PixelBuffer

    type _CData = FFI.CData


__all__ = (
    "NULL_POINTER",
    "FloatBuffer",
    "GlFunction",
    "NativeBuffer",
    "UIntBuffer",
    "address_of",
    "copy_to_native",
    "ctype_of",
    "get_gl_func",
    "get_gl_integer",
    "has_gl_func",
    "is_null",
    "new_float_buffer",
    "new_uint_buffer",
    "proc_address",
    "ptr",
    "reset_gl_funcs",
    "to_int",
)


_T = TypeVar("_T", int, float)


class GlFunction(Protocol):
    """A resolved OpenGL entry point (cffi function pointer)."""

    def __call__(self, *args: object) -> object:
        """Invoke the GL function; arguments and result follow its C signature."""
        ...


class NativeBuffer(Protocol[_T]):
    """Native C array buffer supporting indexed read/write access."""

    def __getitem__(self, index: int, /) -> _T:
        """Return the element at ``index``."""
        ...

    def __setitem__(self, index: int, value: _T, /) -> None:
        """Set the element at ``index``."""
        ...

    def __len__(self) -> int:
        """Return the number of elements in the buffer."""
        ...


type UIntBuffer = NativeBuffer[int]
type FloatBuffer = NativeBuffer[float]

NULL_POINTER: object = rl.ffi.NULL
"""cffi ``NULL``; compare with :func:`is_null`."""

_gl_funcs: dict[str, GlFunction] = {}
_scratch_int: _CData = rl.ffi.new("int[1]")


def ptr(value: Any) -> Any:
    """Return a CFFI pointer to a raylib struct when given a by-value cdata."""
    try:
        return rl.ffi.addressof(value)
    except (AttributeError, TypeError):
        return value


def _native(value: object) -> _CData:
    """View an opaque pointer/function value as a cffi ``CData`` (no conversion)."""
    return cast("_CData", value)


def is_null(pointer: object) -> bool:
    """Return ``True`` if ``pointer`` is ``None`` or a NULL cffi pointer."""
    return pointer is None or (pointer == rl.ffi.NULL)


def ctype_of(value: object) -> object:
    """Return the cffi ctype of a native value (raises ``TypeError`` for non-cdata)."""
    return rl.ffi.typeof(_native(value))


def to_int(value: object, *, unsigned: bool = False) -> int:
    """Convert a GL return value (Python int or cffi integer) to ``int``.

    Args:
        value: Python integer or cffi scalar integer.
        unsigned: Cast as ``uint64_t`` instead of ``int64_t`` to preserve high bits
            for 64-bit handles/sync objects.
    """
    if isinstance(value, int):
        return value
    target_type = "uint64_t" if unsigned else "int64_t"
    return int(rl.ffi.cast(target_type, _native(value)))


def address_of(symbol: object) -> int:
    """Return the integer address of a cffi function pointer / symbol."""
    return int(rl.ffi.cast("uintptr_t", _native(symbol)))


def _lookup_proc(name: str) -> int | None:
    """Try raylib's loader first, then GLFW's; ``None`` if both fail."""
    encoded = bstr(name)
    for loader_name in ("rlGetProcAddress", "glfwGetProcAddress"):
        loader = getattr(rl, loader_name, None)
        if loader is None:
            continue
        try:
            raw = loader(encoded)
            if not is_null(raw) and raw != 0:
                return address_of(raw)
        except (AttributeError, TypeError, ValueError, RuntimeError):
            continue
    return None


def proc_address(name: str) -> int:
    """Resolve a GL function address through available context loaders.

    Args:
        name: GL function name (e.g. ``"glDrawElements"``).

    Returns:
        The function address as an integer.

    Raises:
        RuntimeError: If the symbol cannot be resolved.
    """
    addr = _lookup_proc(name)
    if addr is None:
        raise RuntimeError(f"Failed to resolve OpenGL symbol: {name}")
    return addr


def get_gl_func(name: str, signature: str) -> GlFunction:
    """Resolve and cache an OpenGL function pointer.

    Args:
        name: GL function name (e.g. ``"glEnable"``).
        signature: CFFI signature used to cast the function pointer.

    Returns:
        FFI callable for the GL function.

    Raises:
        RuntimeError: If the function pointer cannot be found.
    """
    cached = _gl_funcs.get(name)
    if cached is not None:
        return cached

    addr = proc_address(name)
    func: GlFunction = rl.ffi.cast(signature, addr)
    _gl_funcs[name] = func
    return func


def new_uint_buffer(size: int, values: Sequence[int] | None = None) -> UIntBuffer:
    """Allocate a native ``unsigned int[size]`` array.

    Args:
        size: Number of elements.
        values: Optional initial values.
    """
    init = list(values) if values is not None else None
    return cast("UIntBuffer", rl.ffi.new(f"unsigned int[{size}]", init))


def new_float_buffer(values: Sequence[float]) -> FloatBuffer:
    """Allocate a native ``float[N]`` array initialised from ``values``."""
    return cast("FloatBuffer", rl.ffi.new(f"float[{len(values)}]", list(values)))


def get_gl_integer(parameter: int) -> int:
    """Read a scalar OpenGL integer state value through the shared FFI facade.

    Args:
        parameter: OpenGL state enumeration accepted by ``glGetIntegerv``.

    Returns:
        The current state value.
    """
    _scratch_int[0] = 0
    get_gl_func("glGetIntegerv", "void(*)(unsigned int, int*)")(parameter, _scratch_int)
    return int(_scratch_int[0])


def copy_to_native(destination: object, source: PixelBuffer, size: int) -> None:
    """Copy ``size`` bytes of ``source`` into a native pointer (``memmove``)."""
    if isinstance(source, (bytes, bytearray)):
        rl.ffi.memmove(_native(destination), source, size)
    elif isinstance(source, memoryview):
        data: bytes | memoryview = source if source.c_contiguous else source.tobytes()
        rl.ffi.memmove(_native(destination), data, size)
    else:
        with memoryview(source) as mv:
            if mv.c_contiguous:
                with mv.cast("B") as raw:
                    rl.ffi.memmove(_native(destination), raw, size)
            else:
                rl.ffi.memmove(_native(destination), mv.tobytes(), size)


def reset_gl_funcs() -> None:
    """Clear the cached GL function pointers (tests / context re-creation)."""
    _gl_funcs.clear()


def has_gl_func(name: str) -> bool:
    """Return ``True`` if ``name`` is already cached in ``_gl_funcs``."""
    return name in _gl_funcs
