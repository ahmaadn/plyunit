from enum import IntEnum


class ShaderUniform(IntEnum):
    """Uniform type IDs matching raylib ``SHADER_UNIFORM_*`` constants."""

    FLOAT = 0  # Single float uniform.
    VEC2 = 1  # 2-component (float) vector uniform.
    VEC3 = 2  # 3-component (float) vector uniform.
    VEC4 = 3  # 4-component (float) vector uniform.
    INT = 4  # Single integer uniform.
    IVEC2 = 5  # 2-component (integer) vector uniform.
    IVEC3 = 6  # 3-component (integer) vector uniform.
    IVEC4 = 7  # 4-component (integer) vector uniform.
    SAMPLER2D = 8  # 2D texture sampler.
