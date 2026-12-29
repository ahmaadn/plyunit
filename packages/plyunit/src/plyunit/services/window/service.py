"""Raylib window, display scaling, VSync, graphics, and frame-clock service."""

from __future__ import annotations

from collections import deque
from collections.abc import Generator
from contextlib import contextmanager
from math import isfinite
from pathlib import Path
from typing import TYPE_CHECKING

import raylib as rl
from raylib.enums import TextureFilter

from plyunit.core.types import ColorType
from plyunit.core.units.service_unit import ServiceUnit
from plyunit.utils import math
from plyunit.utils.text import bstr

from ._layout import (
    compute_viewport,
    compute_virtual_size,
)
from ._types import (
    DisplayMode,
    ScaleMode,
    StretchMode,
    Viewport,
)

if TYPE_CHECKING:
    from plyunit.core.schema_config import GraphicsConfig

__all__ = ("Window",)


class Window(ServiceUnit):
    """Global window service for display, virtual canvas, graphics, and frame clock."""

    def __init__(self) -> None:
        """Initialize the window service with default display and frame-clock state."""
        super().__init__(name="Window", tags={"service", "window"})
        self.dt: float = 0.0
        self.unscaled_dt: float = 0.0
        self.total_time: float = 0.0
        self.frame_count: int = 0
        self.time_scale: float = 1.0
        self.fixed_delta_time: float = 0.0
        self.max_frame_delta_time: float = 0.0
        self.accumulator: float = 0.0
        self.alpha: float = 0.0
        self.fixed_steps: int = 0
        self._scale_before_pause: float = 1.0
        self._frame_time_samples: deque[float] = deque(maxlen=60)

        self._display_mode: DisplayMode = DisplayMode.WINDOWED
        self._scale_mode: ScaleMode = ScaleMode.LETTERBOX
        self._stretch_mode: StretchMode = StretchMode.VIEWPORT
        self._texture_filter: TextureFilter | None = None
        self._letterbox_color: ColorType = (0, 0, 0, 0)
        self._windowed_size: tuple[int, int] = (0, 0)
        self._window_size: tuple[int, int] = (0, 0)
        self._base_virtual_size: tuple[int, int] | None = None
        self._virtual_size: tuple[int, int] = (0, 0)
        self._viewport: Viewport = Viewport(0.0, 0.0, 0.0, 0.0, 1.0, 1.0)
        self._virtual_target: rl.RenderTexture | None = None
        self._virtual_active: bool = False
        self._map_mouse: bool = False
        self._mouse_mapped: bool = False

        self._vsync: bool = False
        self._msaa_4x: bool = False
        self._high_dpi: bool = False
        self._always_run: bool = False
        self._transparent: bool = False
        self._resizable: bool = False
        self._target_fps: int = 0
        self._pending_screenshot: Path | None = None
        self._window_open: bool = False

    @property
    def display_mode(self) -> DisplayMode:
        """Current window presentation mode."""
        return self._display_mode

    @property
    def scale_mode(self) -> ScaleMode:
        """Current virtual-canvas scaling mode."""
        return self._scale_mode

    @property
    def stretch_mode(self) -> StretchMode:
        """Current stretch mode (``VIEWPORT`` offscreen RT or ``CANVAS_ITEMS``)."""
        return self._stretch_mode

    @property
    def texture_filter(self) -> TextureFilter | None:
        """Configured sampling filter override, or ``None`` for auto."""
        return self._texture_filter

    @property
    def letterbox_color(self) -> ColorType:
        """RGBA clear color used around the virtual viewport."""
        return self._letterbox_color

    @property
    def window_size(self) -> tuple[int, int]:
        """Current physical window size ``(width, height)`` in pixels."""
        return self._window_size

    @property
    def virtual_size(self) -> tuple[int, int]:
        """Active virtual canvas size ``(width, height)`` in pixels."""
        return self._virtual_size

    @property
    def viewport(self) -> Viewport:
        """Computed destination viewport rect and scale factors inside the window."""
        return self._viewport

    @property
    def has_virtual_canvas(self) -> bool:
        """Whether virtual-canvas sizing/scaling is configured on this window."""
        return self._base_virtual_size is not None or self._virtual_target is not None

    @property
    def is_virtual_active(self) -> bool:
        """Whether rendering is currently directed into :meth:`virtual_frame`."""
        return self._virtual_active

    @property
    def is_mouse_mapped(self) -> bool:
        """Whether raylib mouse coordinates are currently scaled to virtual space."""
        return self._mouse_mapped

    @property
    def virtual_target(self) -> rl.RenderTexture | None:
        """Raylib render target used by :meth:`virtual_frame`, if allocated."""
        return self._virtual_target

    @property
    def msaa_4x(self) -> bool:
        """Whether 4x MSAA was requested at window creation."""
        return self._msaa_4x

    @property
    def high_dpi(self) -> bool:
        """Whether HiDPI scaling was requested at window creation."""
        return self._high_dpi

    @property
    def transparent(self) -> bool:
        """Whether a transparent framebuffer was requested at window creation."""
        return self._transparent

    def init_window(
        self,
        width: int,
        height: int,
        title: str,
        *,
        graphics: GraphicsConfig,
        target_fps: int,
    ) -> None:
        """Configure raylib flags, open the native window, and apply display settings.

        Args:
            width: Initial window width in pixels. Must be > 0.
            height: Initial window height in pixels. Must be > 0.
            title: Window title text.
            graphics: :class:`GraphicsConfig` controlling VSync, MSAA,
                display mode, scale mode, virtual size, and window flags.
            target_fps: Render FPS cap used when VSync is disabled.

        Raises:
            ValueError: If width/height is not positive or target_fps < 0.
        """
        if width <= 0 or height <= 0:
            raise ValueError("width and height must be > 0")
        if target_fps < 0:
            raise ValueError("target_fps must be >= 0")

        cfg = graphics
        cfg.validate()

        self._vsync = cfg.vsync
        self._msaa_4x = cfg.msaa_4x
        self._high_dpi = cfg.high_dpi
        self._always_run = cfg.always_run
        self._transparent = cfg.transparent
        self._resizable = cfg.resizable
        self._target_fps = target_fps

        self._display_mode = DisplayMode.WINDOWED
        self._scale_mode = ScaleMode(cfg.scale_mode)
        self._stretch_mode = StretchMode(cfg.stretch_mode)
        self._texture_filter = (
            None if cfg.texture_filter is None else TextureFilter(cfg.texture_filter)
        )
        self._letterbox_color = cfg.letterbox_color
        self._map_mouse = cfg.map_mouse

        rl.SetConfigFlags(self._build_config_flags(cfg))
        rl.InitWindow(width, height, bstr(title))
        self._window_open = True

        if cfg.min_window_size is not None:
            rl.SetWindowMinSize(cfg.min_window_size[0], cfg.min_window_size[1])

        initial_size = (width, height)
        self._windowed_size = initial_size
        self._window_size = initial_size

        if cfg.detect_monitor:
            mon_w, mon_h = self.get_monitor_size()
            if mon_w > 0 and mon_h > 0:
                self._windowed_size = (mon_w, mon_h)
                self._window_size = (mon_w, mon_h)
                if cfg.display_mode is DisplayMode.WINDOWED:
                    rl.SetWindowSize(mon_w, mon_h)
                    self.center_window()

        if cfg.virtual_size is not None:
            self._base_virtual_size = cfg.virtual_size
            self._rebuild_virtual_layout()
        else:
            self._base_virtual_size = None
            self._virtual_size = self._window_size
            self._viewport = Viewport(
                0.0,
                0.0,
                float(self._window_size[0]),
                float(self._window_size[1]),
                1.0,
                1.0,
            )

        if cfg.display_mode is not DisplayMode.WINDOWED:
            self.set_display_mode(cfg.display_mode)

        rl.SetTargetFPS(0 if self._vsync else self._target_fps)

    def close_window(self) -> None:
        """Release virtual render targets, reset mouse mapping, and close the window."""
        if self._virtual_target is not None:
            rl.UnloadRenderTexture(self._virtual_target)
            self._virtual_target = None
        if self._mouse_mapped:
            rl.SetMouseOffset(0, 0)
            rl.SetMouseScale(1.0, 1.0)
            self._mouse_mapped = False
        self._virtual_active = False
        self._window_open = False
        self._pending_screenshot = None
        rl.CloseWindow()

    def window_should_close(self) -> bool:
        """Return True if the OS or user has requested the window close."""
        return rl.WindowShouldClose()

    def set_target_fps(self, fps: int) -> None:
        """Set the render FPS cap; zero disables the limit.

        Args:
            fps: Non-negative frame-rate target.

        Raises:
            ValueError: If the requested frame rate is negative.
        """
        if fps < 0:
            raise ValueError("fps must be >= 0")
        self._target_fps = fps
        rl.SetTargetFPS(fps)

    def is_vsync(self) -> bool:
        """Return True if VSync is enabled."""
        return self._vsync

    def set_vsync(self, enabled: bool) -> None:
        """Enable or disable VSync and adjust FPS capping to prevent judder."""
        self._vsync = enabled
        self._set_window_flag(rl.FLAG_VSYNC_HINT, self._vsync)
        if self._window_open:
            rl.SetTargetFPS(0 if self._vsync else self._target_fps)

    def is_always_run(self) -> bool:
        """Return True if the loop keeps running when unfocused/minimized."""
        return self._always_run

    def set_always_run(self, enabled: bool) -> None:
        """Enable or disable running while unfocused or minimized."""
        self._always_run = enabled
        self._set_window_flag(rl.FLAG_WINDOW_ALWAYS_RUN, self._always_run)

    def is_resizable(self) -> bool:
        """Return True if the window can be resized interactively."""
        return self._resizable

    def set_resizable(self, enabled: bool) -> None:
        """Enable or disable interactive window resizing."""
        self._resizable = enabled
        self._set_window_flag(rl.FLAG_WINDOW_RESIZABLE, self._resizable)

    def set_texture_filter(self, mode: TextureFilter | int | None) -> None:
        """Set the sampling filter used when presenting the virtual canvas."""
        self._texture_filter = None if mode is None else TextureFilter(mode)
        self._apply_texture_filter()

    def set_letterbox_color(self, color: ColorType) -> None:
        """Set the RGBA clear color used around the virtual viewport."""
        self._letterbox_color = color

    def begin_drawing(self) -> None:
        """Start a new drawing frame on the physical window backbuffer.

        When a :meth:`virtual_frame` is active, this is a no-op because
        rendering is already routed into the virtual render target.
        """
        if self._virtual_active:
            return
        rl.BeginDrawing()

    def end_drawing(self) -> None:
        """Capture any pending screenshot, finish the frame, and swap buffers.

        When a :meth:`virtual_frame` is active, this is a no-op; the enclosing
        loop presents the virtual target and swaps buffers.
        """
        if self._virtual_active:
            return
        pending = self._pending_screenshot
        self._pending_screenshot = None
        try:
            if pending is not None:
                rl.TakeScreenshot(bstr(str(pending)))
        finally:
            rl.EndDrawing()

    def clear_background(self, color: ColorType) -> None:
        """Clear the active framebuffer (virtual target or backbuffer) to ``color``."""
        rl.ClearBackground(color)

    def screenshot(self, path: str | Path) -> Path:
        """Schedule a screenshot at the end of the current frame."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        self._pending_screenshot = target
        return target

    def set_scale_mode(self, mode: ScaleMode | str) -> None:
        """Change the virtual-canvas scaling policy and rebuild layout immediately."""
        self._scale_mode = ScaleMode(mode)
        self._sync_layout(force=True)

    def set_stretch_mode(self, mode: StretchMode | str) -> None:
        """Switch between ``VIEWPORT`` (offscreen RT) and ``CANVAS_ITEMS`` (native)."""
        target = StretchMode(mode)
        if target is self._stretch_mode:
            return
        self._stretch_mode = target
        if target is StretchMode.CANVAS_ITEMS and self._virtual_target is not None:
            rl.UnloadRenderTexture(self._virtual_target)
            self._virtual_target = None
        self._sync_layout(force=True)

    def set_virtual_size(self, width: int, height: int) -> None:
        """Set the base virtual canvas dimensions ``(width, height)``."""
        if width <= 0 or height <= 0:
            raise ValueError("virtual width and height must be > 0")
        self._base_virtual_size = (width, height)
        self._sync_layout(force=True)

    @contextmanager
    def virtual_frame(self) -> Generator[None]:
        """Route draw calls into the virtual canvas or native scaled viewport.

        In :attr:`StretchMode.VIEWPORT`, draws into an offscreen
        ``RenderTexture`` sized to :attr:`virtual_size` (presented later by
        :meth:`present_virtual`).

        In :attr:`StretchMode.CANVAS_ITEMS`, draws directly to the physical
        backbuffer at native window resolution using a viewport scissor and
        ``rlgl`` transform matrix so shapes, lines, meshes, and fonts stay
        razor-sharp at any window size or fullscreen.
        """
        if not self._window_open:
            raise RuntimeError("Window must be initialized before virtual_frame()")
        if self._base_virtual_size is None:
            self._base_virtual_size = self._window_size
            self._sync_layout(force=True)

        if self._stretch_mode is StretchMode.CANVAS_ITEMS:
            vp = self._viewport
            self._virtual_active = True
            rl.BeginDrawing()
            rl.ClearBackground(self._letterbox_color)
            rl.BeginScissorMode(int(vp.x), int(vp.y), int(vp.width), int(vp.height))
            self.apply_virtual_matrix()
            try:
                yield
            finally:
                rl.rlDrawRenderBatchActive()
                rl.rlSetMatrixModelview(rl.MatrixIdentity())
                rl.EndScissorMode()
                self._virtual_active = False
                pending = self._pending_screenshot
                self._pending_screenshot = None
                try:
                    if pending is not None:
                        rl.TakeScreenshot(bstr(str(pending)))
                finally:
                    rl.EndDrawing()
            return

        target = self._ensure_virtual_target()
        self._virtual_active = True
        rl.BeginTextureMode(target)
        try:
            yield
        finally:
            self._virtual_active = False
            rl.EndTextureMode()

    def virtual_matrix(self) -> rl.Matrix:
        """Return the ``CANVAS_ITEMS`` modelview matrix mapping virtual to window px."""
        vp = self._viewport
        return rl.MatrixMultiply(
            rl.MatrixScale(vp.scale_x, vp.scale_y, 1.0),
            rl.MatrixTranslate(vp.x, vp.y, 0.0),
        )

    def apply_virtual_matrix(self) -> None:
        """Apply the active ``CANVAS_ITEMS`` viewport matrix to RLGL modelview."""
        if not (
            self._virtual_active and self._stretch_mode is StretchMode.CANVAS_ITEMS
        ):
            return
        rl.rlDrawRenderBatchActive()
        rl.rlSetMatrixModelview(self.virtual_matrix())

    def rebind_virtual_target(self) -> None:
        """Re-bind the virtual render texture or restore ``CANVAS_ITEMS`` state."""
        if not self._virtual_active:
            return
        if self._stretch_mode is StretchMode.CANVAS_ITEMS:
            vp = self._viewport
            rl.BeginScissorMode(int(vp.x), int(vp.y), int(vp.width), int(vp.height))
            self.apply_virtual_matrix()
        elif self._virtual_target is not None:
            rl.BeginTextureMode(self._virtual_target)

    def present_virtual(self, clear_color: ColorType | None = None) -> None:
        """Clear the backbuffer and blit the virtual canvas into :attr:`viewport`.

        No-op in :attr:`StretchMode.CANVAS_ITEMS` because rendering already
        wrote directly to the physical backbuffer.
        """
        if self._stretch_mode is StretchMode.CANVAS_ITEMS:
            return
        if self._virtual_target is None:
            raise RuntimeError("present_virtual() called before virtual_frame()")
        vp = self._viewport
        vw, vh = self._virtual_size
        rl.ClearBackground(
            self._letterbox_color if clear_color is None else clear_color
        )
        rl.DrawTexturePro(
            self._virtual_target.texture,
            (0.0, 0.0, float(vw), float(-vh)),
            (vp.x, vp.y, vp.width, vp.height),
            (0.0, 0.0),
            0.0,
            (255, 255, 255, 255),
        )

    def set_window_title(self, title: str) -> None:
        """Change the native window title."""
        rl.SetWindowTitle(bstr(title))

    def get_screen_width(self) -> int:
        """Return the current physical window width in pixels."""
        return rl.GetScreenWidth()

    def get_screen_height(self) -> int:
        """Return the current physical window height in pixels."""
        return rl.GetScreenHeight()

    def get_current_monitor(self) -> int:
        """Return the index of the monitor containing the window."""
        return rl.GetCurrentMonitor()

    def get_monitor_count(self) -> int:
        """Return the number of connected physical monitors."""
        return rl.GetMonitorCount()

    def get_monitor_size(self, monitor: int | None = None) -> tuple[int, int]:
        """Return ``(width, height)`` in pixels for ``monitor``."""
        target = self.get_current_monitor() if monitor is None else monitor
        return rl.GetMonitorWidth(target), rl.GetMonitorHeight(target)

    def get_monitor_refresh_rate(self, monitor: int | None = None) -> int:
        """Return the refresh rate (Hz) for ``monitor`` (defaults to current)."""
        target = self.get_current_monitor() if monitor is None else monitor
        return rl.GetMonitorRefreshRate(target)

    def center_window(self, monitor: int | None = None) -> None:
        """Center the window on ``monitor`` (defaults to current monitor)."""
        target = self.get_current_monitor() if monitor is None else monitor
        origin = rl.GetMonitorPosition(target)
        mon_w, mon_h = self.get_monitor_size(target)
        win_w, win_h = self.get_screen_width(), self.get_screen_height()
        x = origin.x + (mon_w - win_w) // 2
        y = origin.y + (mon_h - win_h) // 2
        rl.SetWindowPosition(int(x), int(max(y, 0)))

    def set_window_size(self, width: int, height: int, *, center: bool = True) -> None:
        """Resize windowed bounds; non-windowed modes store the size for restore."""
        if width <= 0 or height <= 0:
            raise ValueError("width and height must be > 0")
        size = (width, height)
        self._windowed_size = size
        if self._display_mode is DisplayMode.WINDOWED:
            rl.SetWindowSize(size[0], size[1])
            if center:
                self.center_window()
        self._sync_layout(force=True)

    def is_fullscreen(self) -> bool:
        """Return True if the window is currently in exclusive fullscreen mode."""
        return self._display_mode is DisplayMode.FULLSCREEN or rl.IsWindowFullscreen()

    def is_borderless(self) -> bool:
        """Return True if the window is currently in borderless windowed mode."""
        return self._display_mode is DisplayMode.BORDERLESS or rl.IsWindowState(
            rl.FLAG_BORDERLESS_WINDOWED_MODE
        )

    def set_display_mode(self, mode: DisplayMode | str) -> None:
        """Switch between ``WINDOWED``, ``BORDERLESS``, and ``FULLSCREEN`` modes."""
        target = DisplayMode(mode)
        self._sync_layout()
        if target is self._display_mode:
            return
        previous, self._display_mode = self._display_mode, target
        if previous is DisplayMode.FULLSCREEN:
            rl.ToggleFullscreen()
        elif previous is DisplayMode.BORDERLESS:
            rl.ToggleBorderlessWindowed()

        if target is DisplayMode.WINDOWED:
            rl.SetWindowSize(self._windowed_size[0], self._windowed_size[1])
            self.center_window()
        elif target is DisplayMode.BORDERLESS:
            rl.ToggleBorderlessWindowed()
        else:
            mon_w, mon_h = self.get_monitor_size()
            if mon_w > 0 and mon_h > 0:
                rl.SetWindowSize(mon_w, mon_h)
            rl.ToggleFullscreen()
        self._sync_layout(force=True)

    def is_focused(self) -> bool:
        """Return True if the window currently has input focus."""
        return rl.IsWindowFocused()

    def is_resized(self) -> bool:
        """Return True if the window was resized on the last frame."""
        return rl.IsWindowResized()

    def get_frame_time(self) -> float:
        """Return the raw, unclamped delta time reported by the backend."""
        return float(rl.GetFrameTime())

    def get_fps(self) -> int:
        """Return the backend-reported instantaneous FPS."""
        return rl.GetFPS()

    @property
    def average_fps(self) -> float:
        """Return the FPS averaged over the last 60 sampled frames."""
        if not self._frame_time_samples:
            return 0.0
        mean_dt = sum(self._frame_time_samples) / len(self._frame_time_samples)
        if mean_dt <= 0.0:
            return 0.0
        return 1.0 / mean_dt

    def start_frame(self) -> None:
        """Sync window/virtual layout if open, then advance the frame clock."""
        self._sync_layout()
        raw_dt = math.clamp(
            self.get_frame_time(),
            0.0,
            self.max_frame_delta_time,
        )
        self.unscaled_dt = raw_dt
        self.dt = raw_dt * self.time_scale
        self.total_time += raw_dt
        self.frame_count += 1
        self.accumulator += self.dt
        self._frame_time_samples.append(raw_dt)

    def consume_fixed_steps(self, max_steps: int) -> int:
        """Consume at most ``max_steps`` fixed updates from the accumulator."""
        if max_steps <= 0:
            raise ValueError("max_steps must be > 0")
        if self.fixed_delta_time <= 0.0:
            self.alpha = 0.0
            return 0

        steps = 0
        while self.accumulator >= self.fixed_delta_time and steps < max_steps:
            self.accumulator -= self.fixed_delta_time
            steps += 1

        if steps == max_steps and self.accumulator >= self.fixed_delta_time:
            self.accumulator = 0.0

        self.alpha = self.accumulator / self.fixed_delta_time
        self.fixed_steps += steps
        return steps

    def set_time_scale(self, value: float) -> None:
        """Set the multiplier applied to raw delta time (e.g. for slow-mo)."""
        value = float(value)
        if value < 0.0 or not isfinite(value):
            raise ValueError("time_scale must be >= 0 and finite")
        self.time_scale = value

    def set_fixed_timestep_hz(self, hz: int) -> None:
        """Set the fixed-update rate in hertz (e.g. 60 -> 1/60s steps)."""
        if hz <= 0:
            raise ValueError("fixed timestep hz must be > 0")
        self.fixed_delta_time = 1.0 / float(hz)

    @property
    def is_paused(self) -> bool:
        """Whether the frame clock is paused (time_scale == 0)."""
        return self.time_scale == 0.0

    def pause(self) -> None:
        """Pause the frame clock, remembering the current time scale."""
        if self.is_paused:
            return
        self._scale_before_pause = self.time_scale
        self.time_scale = 0.0

    def resume(self) -> None:
        """Resume the frame clock at the time scale active before pause()."""
        if not self.is_paused:
            return
        self.time_scale = self._scale_before_pause

    def reset(self) -> None:
        """Reset frame-clock state while leaving the native window untouched."""
        self.dt = 0.0
        self.unscaled_dt = 0.0
        self.total_time = 0.0
        self.frame_count = 0
        self.time_scale = 1.0
        self.accumulator = 0.0
        self.alpha = 0.0
        self.fixed_steps = 0
        self._scale_before_pause = 1.0
        self._frame_time_samples.clear()

    @staticmethod
    def _build_config_flags(cfg: GraphicsConfig) -> int:
        """Build the raylib ``ConfigFlags`` bitmask from ``GraphicsConfig``."""
        flags = 0
        if cfg.resizable:
            flags |= rl.FLAG_WINDOW_RESIZABLE
        if cfg.vsync:
            flags |= rl.FLAG_VSYNC_HINT
        if cfg.msaa_4x:
            flags |= rl.FLAG_MSAA_4X_HINT
        if cfg.high_dpi:
            flags |= rl.FLAG_WINDOW_HIGHDPI
        if cfg.always_run:
            flags |= rl.FLAG_WINDOW_ALWAYS_RUN
        if cfg.transparent:
            flags |= rl.FLAG_WINDOW_TRANSPARENT
        return flags

    def _set_window_flag(self, flag: int, enabled: bool) -> None:
        """Toggle a single runtime raylib window state flag when open."""
        if not self._window_open:
            return
        if enabled:
            rl.SetWindowState(flag)
        else:
            rl.ClearWindowState(flag)

    def _sync_layout(self, *, force: bool = False) -> None:
        """Detect window size changes and recompute virtual canvas/viewport layout."""
        if not self._window_open:
            return
        width = rl.GetScreenWidth()
        height = rl.GetScreenHeight()
        if width <= 0 or height <= 0:
            return
        size = (width, height)
        if not force and size == self._window_size:
            return
        self._window_size = size
        if self._display_mode is DisplayMode.WINDOWED:
            self._windowed_size = size
        if self._base_virtual_size is None:
            self._virtual_size = size
            self._viewport = Viewport(
                0.0,
                0.0,
                float(size[0]),
                float(size[1]),
                1.0,
                1.0,
            )
            return
        self._rebuild_virtual_layout()

    def _rebuild_virtual_layout(self) -> None:
        """Recompute virtual size, viewport, render target, and mouse mapping."""
        if self._base_virtual_size is None:
            return
        virtual = compute_virtual_size(
            self._window_size, self._base_virtual_size, self._scale_mode
        )
        self._viewport = compute_viewport(self._window_size, virtual, self._scale_mode)
        if virtual != self._virtual_size:
            self._virtual_size = virtual
            if self._virtual_target is not None:
                self._rebuild_virtual_target()
        self._apply_texture_filter()
        self._apply_mouse_mapping()

    def _ensure_virtual_target(self) -> rl.RenderTexture:
        """Allocate or resize the virtual canvas ``RenderTexture`` as needed."""
        vw, vh = self._virtual_size
        if (
            self._virtual_target is not None
            and self._virtual_target.texture.width == vw
            and self._virtual_target.texture.height == vh
        ):
            return self._virtual_target
        self._rebuild_virtual_target()
        assert self._virtual_target is not None
        return self._virtual_target

    def _rebuild_virtual_target(self) -> None:
        """Unload any existing virtual render texture and allocate a fresh one."""
        if self._virtual_target is not None:
            rl.UnloadRenderTexture(self._virtual_target)
        vw, vh = self._virtual_size
        self._virtual_target = rl.LoadRenderTexture(vw, vh)
        self._apply_texture_filter()

    def _apply_texture_filter(self) -> None:
        """Apply the active ``TextureFilter`` to the virtual render texture."""
        if self._virtual_target is None:
            return
        if self._texture_filter is not None:
            rl_filter = int(self._texture_filter)
        elif self._scale_mode in (ScaleMode.INTEGER, ScaleMode.EXPAND):
            rl_filter = rl.TEXTURE_FILTER_POINT
        else:
            rl_filter = rl.TEXTURE_FILTER_BILINEAR
        rl.SetTextureFilter(self._virtual_target.texture, rl_filter)

    def _apply_mouse_mapping(self) -> None:
        """Keep raylib mouse coordinates aligned with the virtual viewport."""
        if not self._map_mouse or not self._window_open:
            if self._mouse_mapped:
                rl.SetMouseOffset(0, 0)
                rl.SetMouseScale(1.0, 1.0)
                self._mouse_mapped = False
            return
        vp = self._viewport
        rl.SetMouseOffset(-int(vp.x), -int(vp.y))
        rl.SetMouseScale(1.0 / vp.scale_x, 1.0 / vp.scale_y)
        self._mouse_mapped = True
