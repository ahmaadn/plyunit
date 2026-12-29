from __future__ import annotations

import math
from collections.abc import Sequence
from numbers import Integral, Real

from raylib.enums import ShaderUniformDataType

from plyunit.core.types import UniformValue

__all__ = ("uniform_components",)


_COMPONENT_COUNTS = {
    ShaderUniformDataType.SHADER_UNIFORM_FLOAT: 1,
    ShaderUniformDataType.SHADER_UNIFORM_VEC2: 2,
    ShaderUniformDataType.SHADER_UNIFORM_VEC3: 3,
    ShaderUniformDataType.SHADER_UNIFORM_VEC4: 4,
    ShaderUniformDataType.SHADER_UNIFORM_INT: 1,
    ShaderUniformDataType.SHADER_UNIFORM_IVEC2: 2,
    ShaderUniformDataType.SHADER_UNIFORM_IVEC3: 3,
    ShaderUniformDataType.SHADER_UNIFORM_IVEC4: 4,
    ShaderUniformDataType.SHADER_UNIFORM_UINT: 1,
    ShaderUniformDataType.SHADER_UNIFORM_UIVEC2: 2,
    ShaderUniformDataType.SHADER_UNIFORM_UIVEC3: 3,
    ShaderUniformDataType.SHADER_UNIFORM_UIVEC4: 4,
    ShaderUniformDataType.SHADER_UNIFORM_SAMPLER2D: 1,
}
_FLOAT_UNIFORM_TYPES = frozenset({
    ShaderUniformDataType.SHADER_UNIFORM_FLOAT,
    ShaderUniformDataType.SHADER_UNIFORM_VEC2,
    ShaderUniformDataType.SHADER_UNIFORM_VEC3,
    ShaderUniformDataType.SHADER_UNIFORM_VEC4,
})
_UINT_UNIFORM_TYPES = frozenset({
    ShaderUniformDataType.SHADER_UNIFORM_UINT,
    ShaderUniformDataType.SHADER_UNIFORM_UIVEC2,
    ShaderUniformDataType.SHADER_UNIFORM_UIVEC3,
    ShaderUniformDataType.SHADER_UNIFORM_UIVEC4,
})
_INT_MIN = -(2**31)
_INT_MAX = 2**31 - 1
_UINT_MAX = 2**32 - 1
_FLOAT_MAX = 3.4028234663852886e38


def coerce_uniform_type(
    uniform_type: ShaderUniformDataType | int,
) -> ShaderUniformDataType:
    """Validate and convert an enum or integer to ``ShaderUniformDataType``."""
    if isinstance(uniform_type, bool) or not isinstance(uniform_type, int):
        raise ValueError(f"Unknown shader uniform type: {uniform_type!r}")
    try:
        return ShaderUniformDataType(uniform_type)
    except ValueError:
        raise ValueError(f"Unknown shader uniform type: {uniform_type!r}") from None


def uniform_storage_type(uniform_type: ShaderUniformDataType) -> str:
    """Return the CFFI array element type required by raylib ``SetShaderValue``."""
    if uniform_type in _FLOAT_UNIFORM_TYPES:
        return "float[]"
    if uniform_type in _UINT_UNIFORM_TYPES:
        return "unsigned int[]"
    return "int[]"


def uniform_components(
    value: UniformValue, uniform_type: ShaderUniformDataType | int
) -> tuple[float, ...] | tuple[int, ...]:
    """Validate and convert one scalar or vector uniform.

    Args:
        value: A numeric scalar or sequence, not a backend pointer.
        uniform_type: Uniform type determining the component count and storage.

    Returns:
        A tuple of floats or 32-bit signed/unsigned integers.

    Raises:
        TypeError: If the value or any component is not numeric.
        ValueError: If the type, component count, range, or integer precision is wrong.
    """
    resolved_type = coerce_uniform_type(uniform_type)
    if isinstance(value, Real):
        values = (value,)
    elif isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray)):
        values = tuple(value)
    else:
        raise TypeError("uniform value must be a numeric scalar or sequence")

    expected = _COMPONENT_COUNTS[resolved_type]
    if len(values) != expected:
        raise ValueError(
            f"{resolved_type.name} requires exactly {expected} component(s)"
        )
    if any(not isinstance(component, Real) for component in values):
        raise TypeError("uniform components must be numeric")

    if resolved_type in _FLOAT_UNIFORM_TYPES:
        try:
            floats = tuple(float(component) for component in values)
        except OverflowError as exc:
            raise ValueError(
                "float uniform components must be finite 32-bit values"
            ) from exc
        if any(
            not math.isfinite(component) or abs(component) > _FLOAT_MAX
            for component in floats
        ):
            raise ValueError("float uniform components must be finite 32-bit values")
        return floats

    is_unsigned = resolved_type in _UINT_UNIFORM_TYPES
    min_int = 0 if is_unsigned else _INT_MIN
    max_int = _UINT_MAX if is_unsigned else _INT_MAX
    range_label = "unsigned 32-bit" if is_unsigned else "signed 32-bit"

    integers: list[int] = []
    for component in values:
        if not isinstance(component, Integral) and (
            not math.isfinite(component) or component != int(component)
        ):
            raise ValueError("integer uniform components must be whole numbers")
        integer = int(component)
        if not min_int <= integer <= max_int:
            raise ValueError(
                f"integer uniform components must fit {range_label} storage"
            )
        integers.append(integer)
    return tuple(integers)
