"""Scoped GPU/canvas state context managers (ContextDecorator + ExitStack)."""

from __future__ import annotations

from contextlib import ContextDecorator, ExitStack
from types import TracebackType
from typing import TYPE_CHECKING, Literal

import raylib as rl
from raylib import defines as rl_defs

from . import canvas, stencil
from .enum import BlendMode

if TYPE_CHECKING:
    from plyunit.handler import RenderTexture, Shader

    from .canvas import ColorLike, RectLike

__all__ = (
    "blend_mode",
    "scissor_mode",
    "shader_mode",
    "stencil_mode",
    "texture_mode",
)

_scissor_stack: list[tuple[int, int, int, int]] = []


def _reset_scissor_stack() -> None:
    """Clear the scissor nesting stack (for tests / frame resets)."""
    _scissor_stack.clear()


class _RawShader:
    """Minimal context guard around ``begin_shader_mode`` / ``end_shader_mode``."""

    __slots__ = ("shader",)

    def __init__(self, shader: Shader) -> None:
        self.shader = shader

    def __enter__(self) -> Shader:
        canvas.begin_shader_mode(self.shader)
        return self.shader

    def __exit__(self, *exc: object) -> Literal[False]:
        canvas.end_shader_mode()
        return False


class _RawTexture:
    """Minimal context guard around ``begin_texture_mode`` / ``end_texture_mode``."""

    __slots__ = ("target",)

    def __init__(self, target: RenderTexture) -> None:
        self.target = target

    def __enter__(self) -> RenderTexture:
        canvas.begin_texture_mode(self.target)
        return self.target

    def __exit__(self, *exc: object) -> Literal[False]:
        canvas.end_texture_mode()
        return False


class blend_mode(ContextDecorator):
    """Scoped blend mode supporting standard, custom, and separate blend factors."""

    def __init__(
        self,
        mode: BlendMode | int | None = None,
        src_factor: int | None = None,
        dst_factor: int | None = None,
        equation: int = rl_defs.RL_FUNC_ADD,
        src_rgb: int = rl_defs.RL_SRC_ALPHA,
        dst_rgb: int = rl_defs.RL_ONE_MINUS_SRC_ALPHA,
        src_alpha: int = rl_defs.RL_ONE,
        dst_alpha: int = rl_defs.RL_ONE_MINUS_SRC_ALPHA,
        eq_rgb: int = rl_defs.RL_FUNC_ADD,
        eq_alpha: int = rl_defs.RL_FUNC_ADD,
    ) -> None:
        self.mode = mode
        self.src_factor = src_factor
        self.dst_factor = dst_factor
        self.equation = equation
        self.src_rgb = src_rgb
        self.dst_rgb = dst_rgb
        self.src_alpha = src_alpha
        self.dst_alpha = dst_alpha
        self.eq_rgb = eq_rgb
        self.eq_alpha = eq_alpha

    def begin(self) -> None:
        """Activate the configured blend mode."""
        if self.src_factor is not None and self.dst_factor is not None:
            rl.rlSetBlendFactors(self.src_factor, self.dst_factor, self.equation)
            active = int(BlendMode.CUSTOM)
        elif self.mode is None or int(self.mode) == int(BlendMode.CUSTOM_SEPARATE):
            rl.rlSetBlendFactorsSeparate(
                self.src_rgb,
                self.dst_rgb,
                self.src_alpha,
                self.dst_alpha,
                self.eq_rgb,
                self.eq_alpha,
            )
            active = int(BlendMode.CUSTOM_SEPARATE)
        else:
            active = int(self.mode)
        canvas.begin_blend_mode(active)

    def end(self) -> None:
        """Restore the default blend mode."""
        canvas.end_blend_mode()

    def __enter__(self) -> blend_mode:
        self.begin()
        return self

    def __exit__(self, *exc: object) -> Literal[False]:
        self.end()
        return False


class scissor_mode(ContextDecorator):
    """Scoped scissor clip that restores any enclosing scissor rect on exit."""

    def __init__(
        self,
        x: int = 0,
        y: int = 0,
        width: int = 0,
        height: int = 0,
        *,
        rect: RectLike | None = None,
        intersect: bool = False,
    ) -> None:
        if rect is not None:
            rx, ry, rw, rh = canvas.to_rect(rect)
            self.x, self.y, self.width, self.height = (
                int(rx),
                int(ry),
                int(rw),
                int(rh),
            )
        else:
            self.x, self.y, self.width, self.height = (
                int(x),
                int(y),
                int(width),
                int(height),
            )
        self.intersect = intersect
        self._active = False

    def begin(self) -> None:
        """Activate this scissor rect (clamping to parent if ``intersect=True``)."""
        ax, ay, aw, ah = self.x, self.y, self.width, self.height
        if self.intersect and _scissor_stack:
            px, py, pw, ph = _scissor_stack[-1]
            nx = max(ax, px)
            ny = max(ay, py)
            nw = max(0, min(ax + aw, px + pw) - nx)
            nh = max(0, min(ay + ah, py + ph) - ny)
            ax, ay, aw, ah = nx, ny, nw, nh
        _scissor_stack.append((ax, ay, aw, ah))
        self._active = True
        canvas.begin_scissor_mode(ax, ay, aw, ah)

    def end(self) -> None:
        """Pop this scissor rect and restore the parent clip (or end scissor)."""
        if not self._active:
            return
        self._active = False
        if _scissor_stack:
            _scissor_stack.pop()
        if _scissor_stack:
            px, py, pw, ph = _scissor_stack[-1]
            canvas.begin_scissor_mode(px, py, pw, ph)
        else:
            canvas.end_scissor_mode()

    def __enter__(self) -> scissor_mode:
        self.begin()
        return self

    def __exit__(self, *exc: object) -> Literal[False]:
        self.end()
        return False


class shader_mode(ContextDecorator):
    """Scoped shader mode with optional composed blend mode."""

    def __init__(
        self,
        shader: Shader,
        blend: blend_mode | None = None,
    ) -> None:
        self.shader = shader
        self.blend = blend
        self._stack: ExitStack | None = None

    def begin(self) -> None:
        """Activate the shader and optional blend mode."""
        canvas.begin_shader_mode(self.shader)
        if self.blend is not None:
            self.blend.begin()

    def end(self) -> None:
        """Deactivate the optional blend mode and shader."""
        if self.blend is not None:
            self.blend.end()
        canvas.end_shader_mode()

    def __enter__(self) -> Shader:
        stack = ExitStack()
        stack.enter_context(_RawShader(self.shader))
        if self.blend is not None:
            stack.enter_context(self.blend)
        self._stack = stack
        return self.shader

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> Literal[False]:
        stack = self._stack
        self._stack = None
        if stack is not None:
            stack.__exit__(exc_type, exc_val, exc_tb)
        return False


class texture_mode(ContextDecorator):
    """Scoped render-texture target with optional clear, blend, shader, and scissor."""

    def __init__(
        self,
        target: RenderTexture,
        clear_color: ColorLike | None = None,
        blend: blend_mode | None = None,
        shader: shader_mode | Shader | None = None,
        scissor: scissor_mode | RectLike | None = None,
    ) -> None:
        self.target = target
        self.clear_color = clear_color
        self.blend = blend
        self.shader = (
            shader
            if shader is None or isinstance(shader, shader_mode)
            else shader_mode(shader)
        )
        self.scissor = (
            scissor
            if scissor is None or isinstance(scissor, scissor_mode)
            else scissor_mode(rect=scissor)
        )
        self._stack: ExitStack | None = None

    def begin(self) -> None:
        """Begin drawing to ``target`` and apply configured sub-modes."""
        canvas.begin_texture_mode(self.target)
        if self.clear_color is not None:
            canvas.clear_background(canvas.to_color(self.clear_color))
        if self.blend is not None:
            self.blend.begin()
        if self.shader is not None:
            self.shader.begin()
        if self.scissor is not None:
            self.scissor.begin()

    def end(self) -> None:
        """End configured sub-modes in reverse order and exit texture mode."""
        if self.scissor is not None:
            self.scissor.end()
        if self.shader is not None:
            self.shader.end()
        if self.blend is not None:
            self.blend.end()
        canvas.end_texture_mode()

    def __enter__(self) -> RenderTexture:
        stack = ExitStack()
        stack.enter_context(_RawTexture(self.target))
        if self.clear_color is not None:
            canvas.clear_background(canvas.to_color(self.clear_color))
        if self.blend is not None:
            stack.enter_context(self.blend)
        if self.shader is not None:
            stack.enter_context(self.shader)
        if self.scissor is not None:
            stack.enter_context(self.scissor)
        self._stack = stack
        return self.target

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> Literal[False]:
        stack = self._stack
        self._stack = None
        if stack is not None:
            stack.__exit__(exc_type, exc_val, exc_tb)
        return False


class _StencilMask(ContextDecorator):
    """Context manager for stamping invisible geometry into the stencil buffer."""

    def __init__(self, inverse: bool = False) -> None:
        self.inverse = inverse

    def begin(self) -> None:
        """Begin writing the stencil mask."""
        stencil.begin_stencil_mask()

    def end(self) -> None:
        """Finish writing the stencil mask and switch to stencil testing."""
        if self.inverse:
            stencil.end_stencil_mask_inverse()
        else:
            stencil.end_stencil_mask()

    def __enter__(self) -> _StencilMask:
        self.begin()
        return self

    def __exit__(self, *exc: object) -> Literal[False]:
        self.end()
        return False


class stencil_mode(ContextDecorator):
    """Scoped stencil buffer mask session (normal or inverse)."""

    def __init__(self, inverse: bool = False, *, auto_init: bool = True) -> None:
        self.inverse = inverse
        self.auto_init = auto_init
        self._active = False

    def mask(self) -> _StencilMask:
        """Return a context manager for drawing the invisible stencil mask."""
        return _StencilMask(inverse=self.inverse)

    def begin(self) -> None:
        """Start the stencil session (auto-initializing GL entry points if needed)."""
        if self.auto_init and not stencil.is_stencil_available():
            stencil.init_stencil()
        self._active = True

    def begin_mask(self) -> None:
        """Imperatively begin stamping the stencil mask."""
        if not self._active:
            self.begin()
        stencil.begin_stencil_mask()

    def end_mask(self) -> None:
        """Imperatively finish stamping the stencil mask."""
        if self.inverse:
            stencil.end_stencil_mask_inverse()
        else:
            stencil.end_stencil_mask()

    def end(self) -> None:
        """Disable stencil testing and restore normal rendering."""
        if not self._active:
            return
        self._active = False
        stencil.end_stencil_mode()

    def __enter__(self) -> stencil_mode:
        self.begin()
        return self

    def __exit__(self, *exc: object) -> Literal[False]:
        self.end()
        return False
