"""ImGui — optional immediate-mode UI service for plyunit.

Single service that owns both the Dear ImGui context (imgui-bundle) and the
raylib integration (input bridge + OpenGL pipeline renderer).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import raylib as rl
from imgui_bundle import imgui
from imgui_bundle.python_backends.opengl_backend_programmable import (
    ProgrammablePipelineRenderer,
)

from plyunit.core.units.service_unit import ServiceUnit

if TYPE_CHECKING:
    from plyunit.core.app import App


__all__ = ("ImGui",)

from ._types import DrawCallback

_FALLBACK_DELTA_TIME = 0.001
_SETUP_DELTA_TIME = 1.0 / 60.0

_KEY_MAP: list[tuple[int, imgui.Key]] = [
    (rl.KEY_TAB, imgui.Key.tab),
    (rl.KEY_LEFT, imgui.Key.left_arrow),
    (rl.KEY_RIGHT, imgui.Key.right_arrow),
    (rl.KEY_UP, imgui.Key.up_arrow),
    (rl.KEY_DOWN, imgui.Key.down_arrow),
    (rl.KEY_PAGE_UP, imgui.Key.page_up),
    (rl.KEY_PAGE_DOWN, imgui.Key.page_down),
    (rl.KEY_HOME, imgui.Key.home),
    (rl.KEY_END, imgui.Key.end),
    (rl.KEY_INSERT, imgui.Key.insert),
    (rl.KEY_DELETE, imgui.Key.delete),
    (rl.KEY_BACKSPACE, imgui.Key.backspace),
    (rl.KEY_SPACE, imgui.Key.space),
    (rl.KEY_ENTER, imgui.Key.enter),
    (rl.KEY_ESCAPE, imgui.Key.escape),
    (rl.KEY_APOSTROPHE, imgui.Key.apostrophe),
    (rl.KEY_COMMA, imgui.Key.comma),
    (rl.KEY_MINUS, imgui.Key.minus),
    (rl.KEY_PERIOD, imgui.Key.period),
    (rl.KEY_SLASH, imgui.Key.slash),
    (rl.KEY_SEMICOLON, imgui.Key.semicolon),
    (rl.KEY_EQUAL, imgui.Key.equal),
    (rl.KEY_LEFT_BRACKET, imgui.Key.left_bracket),
    (rl.KEY_BACKSLASH, imgui.Key.backslash),
    (rl.KEY_RIGHT_BRACKET, imgui.Key.right_bracket),
    (rl.KEY_GRAVE, imgui.Key.grave_accent),
    (rl.KEY_CAPS_LOCK, imgui.Key.caps_lock),
    (rl.KEY_SCROLL_LOCK, imgui.Key.scroll_lock),
    (rl.KEY_NUM_LOCK, imgui.Key.num_lock),
    (rl.KEY_PRINT_SCREEN, imgui.Key.print_screen),
    (rl.KEY_PAUSE, imgui.Key.pause),
    (rl.KEY_KP_0, imgui.Key.keypad0),
    (rl.KEY_KP_1, imgui.Key.keypad1),
    (rl.KEY_KP_2, imgui.Key.keypad2),
    (rl.KEY_KP_3, imgui.Key.keypad3),
    (rl.KEY_KP_4, imgui.Key.keypad4),
    (rl.KEY_KP_5, imgui.Key.keypad5),
    (rl.KEY_KP_6, imgui.Key.keypad6),
    (rl.KEY_KP_7, imgui.Key.keypad7),
    (rl.KEY_KP_8, imgui.Key.keypad8),
    (rl.KEY_KP_9, imgui.Key.keypad9),
    (rl.KEY_KP_DECIMAL, imgui.Key.keypad_decimal),
    (rl.KEY_KP_DIVIDE, imgui.Key.keypad_divide),
    (rl.KEY_KP_MULTIPLY, imgui.Key.keypad_multiply),
    (rl.KEY_KP_SUBTRACT, imgui.Key.keypad_subtract),
    (rl.KEY_KP_ADD, imgui.Key.keypad_add),
    (rl.KEY_KP_ENTER, imgui.Key.keypad_enter),
    (rl.KEY_KP_EQUAL, imgui.Key.keypad_equal),
    (rl.KEY_LEFT_SHIFT, imgui.Key.left_shift),
    (rl.KEY_LEFT_CONTROL, imgui.Key.left_ctrl),
    (rl.KEY_LEFT_ALT, imgui.Key.left_alt),
    (rl.KEY_LEFT_SUPER, imgui.Key.left_super),
    (rl.KEY_RIGHT_SHIFT, imgui.Key.right_shift),
    (rl.KEY_RIGHT_CONTROL, imgui.Key.right_ctrl),
    (rl.KEY_RIGHT_ALT, imgui.Key.right_alt),
    (rl.KEY_RIGHT_SUPER, imgui.Key.right_super),
    (rl.KEY_KB_MENU, imgui.Key.menu),
    (rl.KEY_ZERO, imgui.Key._0),
    (rl.KEY_ONE, imgui.Key._1),
    (rl.KEY_TWO, imgui.Key._2),
    (rl.KEY_THREE, imgui.Key._3),
    (rl.KEY_FOUR, imgui.Key._4),
    (rl.KEY_FIVE, imgui.Key._5),
    (rl.KEY_SIX, imgui.Key._6),
    (rl.KEY_SEVEN, imgui.Key._7),
    (rl.KEY_EIGHT, imgui.Key._8),
    (rl.KEY_NINE, imgui.Key._9),
    (rl.KEY_A, imgui.Key.a),
    (rl.KEY_B, imgui.Key.b),
    (rl.KEY_C, imgui.Key.c),
    (rl.KEY_D, imgui.Key.d),
    (rl.KEY_E, imgui.Key.e),
    (rl.KEY_F, imgui.Key.f),
    (rl.KEY_G, imgui.Key.g),
    (rl.KEY_H, imgui.Key.h),
    (rl.KEY_I, imgui.Key.i),
    (rl.KEY_J, imgui.Key.j),
    (rl.KEY_K, imgui.Key.k),
    (rl.KEY_L, imgui.Key.l),
    (rl.KEY_M, imgui.Key.m),
    (rl.KEY_N, imgui.Key.n),
    (rl.KEY_O, imgui.Key.o),
    (rl.KEY_P, imgui.Key.p),
    (rl.KEY_Q, imgui.Key.q),
    (rl.KEY_R, imgui.Key.r),
    (rl.KEY_S, imgui.Key.s),
    (rl.KEY_T, imgui.Key.t),
    (rl.KEY_U, imgui.Key.u),
    (rl.KEY_V, imgui.Key.v),
    (rl.KEY_W, imgui.Key.w),
    (rl.KEY_X, imgui.Key.x),
    (rl.KEY_Y, imgui.Key.y),
    (rl.KEY_Z, imgui.Key.z),
    (rl.KEY_F1, imgui.Key.f1),
    (rl.KEY_F2, imgui.Key.f2),
    (rl.KEY_F3, imgui.Key.f3),
    (rl.KEY_F4, imgui.Key.f4),
    (rl.KEY_F5, imgui.Key.f5),
    (rl.KEY_F6, imgui.Key.f6),
    (rl.KEY_F7, imgui.Key.f7),
    (rl.KEY_F8, imgui.Key.f8),
    (rl.KEY_F9, imgui.Key.f9),
    (rl.KEY_F10, imgui.Key.f10),
    (rl.KEY_F11, imgui.Key.f11),
    (rl.KEY_F12, imgui.Key.f12),
]

# (imgui modifier key, (raylib left key, raylib right key))
_MODIFIER_MAP: tuple[tuple[imgui.Key, tuple[int, int]], ...] = (
    (
        imgui.Key.mod_ctrl,
        (rl.KEY_LEFT_CONTROL, rl.KEY_RIGHT_CONTROL),
    ),
    (
        imgui.Key.mod_shift,
        (rl.KEY_LEFT_SHIFT, rl.KEY_RIGHT_SHIFT),
    ),
    (
        imgui.Key.mod_alt,
        (rl.KEY_LEFT_ALT, rl.KEY_RIGHT_ALT),
    ),
    (
        imgui.Key.mod_super,
        (rl.KEY_LEFT_SUPER, rl.KEY_RIGHT_SUPER),
    ),
)

_MOUSE_BUTTON_MAP: tuple[tuple[int, int], ...] = (
    (rl.MOUSE_BUTTON_LEFT, int(imgui.MouseButton_.left)),
    (rl.MOUSE_BUTTON_RIGHT, int(imgui.MouseButton_.right)),
    (rl.MOUSE_BUTTON_MIDDLE, int(imgui.MouseButton_.middle)),
)


class ImGui(ServiceUnit):
    """Optional ImGui service hooked into the App render frame.

    Owns the ImGui context, the raylib → ImGui input bridge, and the OpenGL
    pipeline renderer.

    Attributes:
        context: The ImGui context (or ``None`` before attach).
        active: ``True`` once the ImGui context is set up and attached to
            the App.
    """

    def __init__(self, *, dark_style: bool, no_ini: bool) -> None:
        """Initialize the ImGui service (empty state until attached).

        Args:
            dark_style: Apply the dark theme to ImGui.
            no_ini: Disable the ``.ini`` file so ImGui does not persist state.
        """
        super().__init__(name="ImGui", tags={"service", "imgui", "ui"})
        self._dark_style = dark_style
        self._no_ini = no_ini
        self._draw_callbacks: list[DrawCallback] = []
        self._app: App | None = None
        self._active = False
        self._context: Any | None = None
        self._renderer: ProgrammablePipelineRenderer | None = None
        self._last_focused = True
        self._modifier_state: list[bool] = [False] * len(_MODIFIER_MAP)

    @property
    def context(self) -> Any | None:
        """The active imgui_bundle context (or ``None`` before attach)."""
        return self._context

    @property
    def active(self) -> bool:
        """``True`` while the service is attached and active."""
        return self._active

    def add_draw(self, callback: DrawCallback) -> None:
        """Register an additional ImGui panel callback (called after NewFrame).

        Args:
            callback: Argument-less callable that draws a panel.
        """
        if callback not in self._draw_callbacks:
            self._draw_callbacks.append(callback)

    def remove_draw(self, callback: DrawCallback) -> None:
        """Remove a registered ImGui panel callback.

        Args:
            callback: Callable to remove (silent no-op if absent).
        """
        try:
            self._draw_callbacks.remove(callback)
        except ValueError:
            return

    def set_draw(self, callback: DrawCallback | None) -> None:
        """Replace the whole callback list with a single callback (or clear it).

        Args:
            callback: A single callback, or ``None`` to empty the list.
        """
        self._draw_callbacks.clear()
        if callback is not None:
            self._draw_callbacks.append(callback)

    def clear_draw(self) -> None:
        """Remove all ImGui panel callbacks."""
        self._draw_callbacks.clear()

    def want_capture_mouse(self) -> bool:
        """Return ``True`` if ImGui wants to capture mouse events.

        Returns:
            ``True`` if the context is active and ImGui currently wants
            the mouse.
        """
        if self._context is None:
            return False
        imgui.set_current_context(self._context)
        return bool(imgui.get_io().want_capture_mouse)

    def want_capture_keyboard(self) -> bool:
        """Return ``True`` if ImGui wants to capture keyboard events.

        Returns:
            ``True`` if the context is active and ImGui currently wants
            the keyboard.
        """
        if self._context is None:
            return False
        imgui.set_current_context(self._context)
        return bool(imgui.get_io().want_capture_keyboard)

    def on_attach(self, app: App) -> None:
        """Registry hook — set up the ImGui context and OpenGL renderer.

        Args:
            app: The ``App`` instance receiving this service.
        """
        self._app = app
        self._create_context()
        self._active = True

    def on_detach(self, app: App) -> None:
        """Detach the service from the ``App`` before the window closes.

        Args:
            app: The ``App`` instance this service is being detached from.
        """
        self._destroy_context()
        self._active = False
        self._app = None

    def frame(self, dt: float | None = None) -> None:
        """Run one ImGui frame: NewFrame → draw callbacks → Render.

        Called manually by the user from ``App.update(dt)``, after
        ``renderer.flush_all(...)`` and before ``window.end_drawing()`` so
        ImGui draws on top of the game while still inside the drawing block.

        Args:
            dt: Frame delta time in seconds. ``None`` falls back to
                ``app.window.dt`` (or ``0.0`` when no window is available).
        """
        if not self._active:
            return
        self._begin_frame(self._default_dt() if dt is None else dt)
        for callback in list(self._draw_callbacks):
            callback()
        self._render()

    def _default_dt(self) -> float:
        """Return ``app.window.dt``, or ``0.0`` when no window is available."""
        if self._app is None or self._app.window is None:
            return 0.0
        return float(self._app.window.dt)

    def _create_context(self) -> None:
        """Create the imgui_bundle context and the OpenGL renderer.

        The GL context must already exist (raylib window initialized).
        Does nothing if the context was already created.
        """
        if self._context is not None:
            return
        self._context = imgui.create_context()
        imgui.set_current_context(self._context)
        if self._dark_style:
            imgui.style_colors_dark()
        else:
            imgui.style_colors_light()
        # Creates GL objects + sets RendererHasTextures (official path).
        self._renderer = ProgrammablePipelineRenderer()
        self._configure_io(imgui.get_io())
        self._last_focused = bool(rl.IsWindowFocused())

    def _configure_io(self, io: imgui.IO) -> None:
        """Set backend flags, ini persistence and initial display metrics.

        Args:
            io: The active ``imgui.IO`` object.
        """
        if self._no_ini:
            io.set_ini_filename("")
        io.backend_flags |= int(imgui.BackendFlags_.has_mouse_cursors)
        io.backend_flags |= int(imgui.BackendFlags_.has_set_mouse_pos)
        io.display_size = imgui.ImVec2(
            float(max(rl.GetScreenWidth(), 1)),
            float(max(rl.GetScreenHeight(), 1)),
        )
        io.display_framebuffer_scale = imgui.ImVec2(1.0, 1.0)
        io.delta_time = _SETUP_DELTA_TIME

    def _destroy_context(self) -> None:
        """Destroy the ImGui context and release the OpenGL renderer."""
        if self._context is None:
            return
        imgui.set_current_context(self._context)
        if self._renderer is not None:
            self._renderer.shutdown()
            self._renderer = None
        imgui.destroy_context(self._context)
        self._context = None

    def _begin_frame(self, delta_time: float) -> None:
        """Start a new ImGui frame and feed input events from raylib.

        Args:
            delta_time: Inter-frame delta time in seconds.

        Raises:
            RuntimeError: If the context has not been created yet.
        """
        if self._context is None or self._renderer is None:
            raise RuntimeError("ImGui service must be attached before frame()")
        imgui.set_current_context(self._context)
        io = self._renderer.io
        self._update_display_metrics(io)
        io.delta_time = delta_time if delta_time > 0.0 else _FALLBACK_DELTA_TIME
        self._process_events(io)
        imgui.new_frame()

    def _render(self) -> None:
        """Render ImGui draw data using the programmable OpenGL pipeline."""
        if self._context is None or self._renderer is None:
            return
        imgui.set_current_context(self._context)
        imgui.render()
        # Flush any pending raylib/rlgl batch before custom OpenGL state.
        rl.rlDrawRenderBatchActive()
        self._renderer.render(imgui.get_draw_data())
        # Restore rlgl default texture binding after foreign GL work.
        rl.rlSetTexture(0)
        rl.rlDrawRenderBatchActive()

    @staticmethod
    def _update_display_metrics(io: imgui.IO) -> None:
        """Update display size and HiDPI framebuffer scale from raylib.

        Args:
            io: The active ``imgui.IO`` object.
        """
        screen_w = float(rl.GetScreenWidth())
        screen_h = float(rl.GetScreenHeight())
        io.display_size = imgui.ImVec2(screen_w, screen_h)
        # raylib render size may differ under HiDPI; scale like imp/backend.
        io.display_framebuffer_scale = imgui.ImVec2(
            float(rl.GetRenderWidth()) / max(screen_w, 1.0),
            float(rl.GetRenderHeight()) / max(screen_h, 1.0),
        )

    def _process_events(self, io: imgui.IO) -> None:
        """Bridge raylib events (keyboard/mouse/wheel/focus) to ImGui IO.

        Args:
            io: The active ``imgui.IO`` object.
        """
        focused = bool(rl.IsWindowFocused())
        self._sync_focus(io, focused)
        self._sync_modifiers(io)
        self._sync_keys(io)
        self._sync_text(io)
        if focused:
            self._sync_mouse(io)

    def _sync_focus(self, io: imgui.IO, focused: bool) -> None:
        """Forward window focus changes to ImGui.

        Args:
            io: The active ``imgui.IO`` object.
            focused: Current raylib window focus state.
        """
        if focused == self._last_focused:
            return
        io.add_focus_event(focused)
        self._last_focused = focused

    def _sync_modifiers(self, io: imgui.IO) -> None:
        """Forward Ctrl/Shift/Alt/Super state changes to ImGui.

        Args:
            io: The active ``imgui.IO`` object.
        """
        for index, (im_key, (left, right)) in enumerate(_MODIFIER_MAP):
            down = rl.IsKeyDown(left) or rl.IsKeyDown(right)
            if down == self._modifier_state[index]:
                continue
            io.add_key_event(im_key, down)
            self._modifier_state[index] = down

    @staticmethod
    def _sync_keys(io: imgui.IO) -> None:
        """Forward key press/release events to ImGui.

        Args:
            io: The active ``imgui.IO`` object.
        """
        for ray_key, im_key in _KEY_MAP:
            if rl.IsKeyPressed(ray_key):
                io.add_key_event(im_key, True)
            elif rl.IsKeyReleased(ray_key):
                io.add_key_event(im_key, False)

    @staticmethod
    def _sync_text(io: imgui.IO) -> None:
        """Forward typed characters to ImGui while it wants the keyboard.

        Args:
            io: The active ``imgui.IO`` object.
        """
        if not io.want_capture_keyboard:
            return
        codepoint = rl.GetCharPressed()
        while codepoint != 0:
            io.add_input_character(codepoint)
            codepoint = rl.GetCharPressed()

    def _sync_mouse(self, io: imgui.IO) -> None:
        """Forward mouse position, buttons and wheel to ImGui.

        Args:
            io: The active ``imgui.IO`` object.
        """
        if not io.want_set_mouse_pos:
            mx, my = float(rl.GetMouseX()), float(rl.GetMouseY())
            window = self.one_or_none("@Window", scope="global")
            if window is not None and getattr(window, "is_mouse_mapped", False):
                from plyunit.services.window._layout import virtual_to_window

                mx, my = virtual_to_window(mx, my, window.viewport)
            io.add_mouse_pos_event(mx, my)
        for ray_btn, im_btn in _MOUSE_BUTTON_MAP:
            if rl.IsMouseButtonPressed(ray_btn):
                io.add_mouse_button_event(im_btn, True)
            elif rl.IsMouseButtonReleased(ray_btn):
                io.add_mouse_button_event(im_btn, False)
        wheel = rl.GetMouseWheelMoveV()
        io.add_mouse_wheel_event(float(wheel.x), float(wheel.y))
