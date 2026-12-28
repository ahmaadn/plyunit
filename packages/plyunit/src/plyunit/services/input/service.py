"""Unified cross-device input service (keyboard, mouse, gamepad, touch)."""

from __future__ import annotations

import logging
import math
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any

import raylib as rl

from ._action_map import (
    binding_device,
    binding_strength,
    poll_binding_down,
    poll_binding_pressed,
    poll_binding_released,
    poll_binding_repeat,
)
from ._base import _InputServiceBase
from ._bindings import (
    InputBinding,
    InputDeviceName,
    KeyBinding,
    binding_from_dict,
    binding_to_dict,
)
from ._events import AxisBinding, InputEvents

if TYPE_CHECKING:
    from plyunit.core.types import Vec2Type
    from plyunit.events.event_bus import EventBus

__all__ = ("Input",)

logger = logging.getLogger(__name__)


class Input(_InputServiceBase):
    """Unified cross-device action map and virtual axis service."""

    def __init__(self, *, emit_to_bus: bool = False) -> None:
        super().__init__("Input", tags={"service", "input"})
        self.actions: dict[str, set[int]] = {}
        self.emit_to_bus: bool = emit_to_bus
        self._bindings: dict[str, list[InputBinding]] = {}
        self._axes: dict[str, AxisBinding] = {}
        self._unified_axes: dict[
            str, tuple[tuple[InputBinding, ...], tuple[InputBinding, ...]]
        ] = {}
        self._event_names: dict[str, InputEvents] = {}
        self._prev_analog_down: dict[InputBinding, bool] = {}
        self._last_device: InputDeviceName | None = None
        self._app = None
        self._bus = None

    def on_attach(self, app: Any) -> None:
        super().on_attach(app)
        on_start = getattr(app, "on_start_frame", None)
        if on_start is not None:
            on_start.connect(self._advance_frame_edges)

    def on_detach(self, app: Any) -> None:
        on_start = getattr(app, "on_start_frame", None)
        if on_start is not None:
            on_start.disconnect(self._advance_frame_edges)
        super().on_detach(app)

    def _events_for(self, action: str) -> InputEvents:
        events = self._event_names.get(action)
        if events is None:
            events = self._event_names[action] = InputEvents.for_action(action)
        return events

    def _tracked_analog_bindings(self) -> set[InputBinding]:
        out: set[InputBinding] = set()
        for items in self._bindings.values():
            for b in items:
                if not isinstance(b, KeyBinding):
                    out.add(b)
        for neg, pos in self._unified_axes.values():
            for b in neg:
                if not isinstance(b, KeyBinding):
                    out.add(b)
            for b in pos:
                if not isinstance(b, KeyBinding):
                    out.add(b)
        return out

    def _advance_frame_edges(self) -> None:
        """Snapshot analog/wheel/touch states at frame start for edge detection."""
        tracked = self._tracked_analog_bindings()
        if not tracked:
            self._prev_analog_down.clear()
            return
        new_state: dict[InputBinding, bool] = {}
        for b in tracked:
            cur = poll_binding_down(b)
            new_state[b] = cur
            if cur:
                self._last_device = binding_device(b)
        self._prev_analog_down = new_state

    def update(self, dt: float) -> None:
        """Emit ``action.<name>.*`` (and legacy ``key.<name>.*``) events."""
        _ = dt
        if not self._bus or not self.emit_to_bus:
            self._advance_frame_edges()
            return

        first_step = self._allow_edge()
        action_names = set(self._bindings.keys()) | set(self.actions.keys())
        for action in action_names:
            self._emit_action(self._bus, action, first_step)
        self._advance_frame_edges()

    def _emit_action(self, bus: EventBus, action: str, first_step: bool) -> None:
        # Unified device-neutral action events
        u_pressed = f"action.{action}.pressed"
        u_down = f"action.{action}.down"
        u_released = f"action.{action}.released"

        if first_step and bus.has_listeners(u_pressed):
            dev = self._first_pressed_device(action)
            if dev is not None:
                self._last_device = dev
                bus.defer(
                    u_pressed,
                    action=action,
                    device=dev,
                    strength=self.get_strength(action),
                )
        if bus.has_listeners(u_down):
            dev = self._first_down_device(action)
            if dev is not None:
                self._last_device = dev
                bus.defer(
                    u_down,
                    action=action,
                    device=dev,
                    strength=self.get_strength(action),
                )
        if first_step and bus.has_listeners(u_released):
            dev = self._first_released_device(action)
            if dev is not None:
                bus.defer(u_released, action=action, device=dev, strength=0.0)

        # Legacy keyboard event names (backwards compatibility)
        events = self._events_for(action)
        polls = (
            (events.pressed, self._pressed, True),
            (events.down, self._down, False),
            (events.released, self._released, True),
            (events.repeat, self._repeat, True),
        )
        for name, poll, edge_only in polls:
            if edge_only and not first_step:
                continue
            if bus.has_listeners(name) and poll(action):
                bus.defer(name, action=action, device="Input")

    # ------------------------------------------------------------------
    # Legacy keyboard API (backed by unified _bindings store)
    # ------------------------------------------------------------------

    def map(self, action: str, *keys: int) -> None:
        """Bind an action to keyboard keys."""
        self.actions.setdefault(action, set()).update(keys)
        self.bind(action, *(KeyBinding(k) for k in keys))

    def unmap(self, action: str, *keys: int) -> None:
        """Unbind an action or specific keyboard keys from an action."""
        bound_keys = self.actions.get(action)
        if bound_keys is not None:
            bound_keys.difference_update(keys)
            if not keys or not bound_keys:
                del self.actions[action]
        if not keys:
            self.clear_action(action)
        else:
            self.unbind(action, *(KeyBinding(k) for k in keys))

    def map_axis(
        self,
        name: str,
        *,
        key_neg: Sequence[int] | None = None,
        key_pos: Sequence[int] | None = None,
    ) -> None:
        """Define a 1D virtual axis from keyboard keys."""
        neg = tuple(key_neg or ())
        pos = tuple(key_pos or ())
        self._axes[name] = AxisBinding(key_neg=neg, key_pos=pos)
        self._unified_axes[name] = (
            tuple(KeyBinding(k) for k in neg),
            tuple(KeyBinding(k) for k in pos),
        )

    # ------------------------------------------------------------------
    # Unified cross-device action API
    # ------------------------------------------------------------------

    def bind(self, action: str, *bindings: InputBinding) -> None:
        target = self._bindings.setdefault(action, [])
        for b in bindings:
            if b not in target:
                target.append(b)
            if isinstance(b, KeyBinding):
                self.actions.setdefault(action, set()).add(b.key)

    def unbind(self, action: str, *bindings: InputBinding) -> None:
        target = self._bindings.get(action)
        if target is None:
            return
        if not bindings:
            self.clear_action(action)
            return
        remove_set = set(bindings)
        self._bindings[action] = [b for b in target if b not in remove_set]
        for b in remove_set:
            if isinstance(b, KeyBinding) and action in self.actions:
                self.actions[action].discard(b.key)
                if not self.actions[action]:
                    del self.actions[action]
        if not self._bindings[action]:
            del self._bindings[action]

    def rebind(
        self,
        action: str,
        old_binding: InputBinding,
        new_binding: InputBinding,
    ) -> None:
        target = self._bindings.get(action)
        if target is None or old_binding not in target:
            self.bind(action, new_binding)
            return
        idx = target.index(old_binding)
        if isinstance(old_binding, KeyBinding) and action in self.actions:
            self.actions[action].discard(old_binding.key)
            if not self.actions[action]:
                del self.actions[action]
        if new_binding in target and target.index(new_binding) != idx:
            del target[idx]
        else:
            target[idx] = new_binding
        if isinstance(new_binding, KeyBinding):
            self.actions.setdefault(action, set()).add(new_binding.key)

    def get_bindings(self, action: str) -> tuple[InputBinding, ...]:
        return tuple(self._bindings.get(action, ()))

    def clear_action(self, action: str) -> None:
        self._bindings.pop(action, None)
        self.actions.pop(action, None)

    def bind_axis(
        self,
        name: str,
        *,
        negative: Sequence[InputBinding] = (),
        positive: Sequence[InputBinding] = (),
    ) -> None:
        self._unified_axes[name] = (tuple(negative), tuple(positive))

    def _effective_bindings(self, action: str) -> tuple[InputBinding, ...]:
        unified = self._bindings.get(action)
        if unified:
            return tuple(unified)
        keys = self.actions.get(action)
        if keys:
            return tuple(KeyBinding(k) for k in keys)
        return ()

    def _first_pressed_device(self, action: str) -> InputDeviceName | None:
        for b in self._effective_bindings(action):
            if poll_binding_pressed(b, self._prev_analog_down):
                return binding_device(b)
        return None

    def _first_down_device(self, action: str) -> InputDeviceName | None:
        for b in self._effective_bindings(action):
            if poll_binding_down(b):
                return binding_device(b)
        return None

    def _first_released_device(self, action: str) -> InputDeviceName | None:
        for b in self._effective_bindings(action):
            if poll_binding_released(b, self._prev_analog_down):
                return binding_device(b)
        return None

    def _pressed(self, action: str) -> bool:
        for b in self._effective_bindings(action):
            is_hit = (
                bool(rl.IsKeyPressed(b.key))
                if isinstance(b, KeyBinding)
                else poll_binding_pressed(b, self._prev_analog_down)
            )
            if is_hit:
                self._last_device = binding_device(b)
                return True
        return False

    def _down(self, action: str) -> bool:
        for b in self._effective_bindings(action):
            is_hit = (
                bool(rl.IsKeyDown(b.key))
                if isinstance(b, KeyBinding)
                else poll_binding_down(b)
            )
            if is_hit:
                self._last_device = binding_device(b)
                return True
        return False

    def _released(self, action: str) -> bool:
        for b in self._effective_bindings(action):
            is_hit = (
                bool(rl.IsKeyReleased(b.key))
                if isinstance(b, KeyBinding)
                else poll_binding_released(b, self._prev_analog_down)
            )
            if is_hit:
                return True
        return False

    def _repeat(self, action: str) -> bool:
        return any(
            bool(rl.IsKeyPressedRepeat(b.key))
            if isinstance(b, KeyBinding)
            else poll_binding_repeat(b)
            for b in self._effective_bindings(action)
        )

    def is_pressed(self, action: str) -> bool:
        return self._allow_edge() and self._pressed(action)

    def is_pressed_repeat(self, action: str) -> bool:
        return self._allow_edge() and self._repeat(action)

    def is_down(self, action: str) -> bool:
        return self._down(action)

    def is_released(self, action: str) -> bool:
        return self._allow_edge() and self._released(action)

    def is_up(self, action: str) -> bool:
        bindings = self._effective_bindings(action)
        if not bindings:
            return False
        for b in bindings:
            if isinstance(b, KeyBinding):
                if not rl.IsKeyUp(b.key):
                    return False
            elif poll_binding_down(b):
                return False
        return True

    def get_strength(self, action: str) -> float:
        best = 0.0
        for b in self._effective_bindings(action):
            val = (
                (1.0 if rl.IsKeyDown(b.key) else 0.0)
                if isinstance(b, KeyBinding)
                else binding_strength(b)
            )
            if val > best:
                best = val
                if val > 0.0:
                    self._last_device = binding_device(b)
        return min(1.0, best)

    def get_axis(self, left: str, right: str | None = None) -> float:
        if right is None:
            return self._named_axis(left)
        return self.get_strength(right) - self.get_strength(left)

    def _named_axis(self, name: str) -> float:
        unified = self._unified_axes.get(name)
        if unified is not None:
            neg_bindings, pos_bindings = unified
            neg = 0.0
            for b in neg_bindings:
                s = (
                    (1.0 if rl.IsKeyDown(b.key) else 0.0)
                    if isinstance(b, KeyBinding)
                    else binding_strength(b)
                )
                if s > neg:
                    neg = s
                    if s > 0.0:
                        self._last_device = binding_device(b)
            pos = 0.0
            for b in pos_bindings:
                s = (
                    (1.0 if rl.IsKeyDown(b.key) else 0.0)
                    if isinstance(b, KeyBinding)
                    else binding_strength(b)
                )
                if s > pos:
                    pos = s
                    if s > 0.0:
                        self._last_device = binding_device(b)
            return max(-1.0, min(1.0, pos - neg))

        binding = self._axes.get(name)
        if binding is None:
            return 0.0
        positive = any(map(rl.IsKeyDown, binding.key_pos))
        negative = any(map(rl.IsKeyDown, binding.key_neg))
        return float(positive) - float(negative)

    def get_vector(
        self,
        axis_x: str,
        axis_y: str,
        *,
        normalize: bool = True,
    ) -> Vec2Type:
        vx = self.get_axis(axis_x)
        vy = self.get_axis(axis_y)
        if normalize:
            mag = math.hypot(vx, vy)
            if mag > 1.0:
                vx /= mag
                vy /= mag
        return (vx, vy)

    def last_device(self) -> InputDeviceName | None:
        return self._last_device

    def to_dict(self) -> dict[str, Any]:
        return {
            "actions": {
                action: [binding_to_dict(b) for b in bindings]
                for action, bindings in self._bindings.items()
            },
            "axes": {
                name: {
                    "negative": [binding_to_dict(b) for b in neg],
                    "positive": [binding_to_dict(b) for b in pos],
                }
                for name, (neg, pos) in self._unified_axes.items()
            },
        }

    def load_dict(self, data: Mapping[str, Any], *, replace: bool = True) -> None:
        if not isinstance(data, Mapping):
            raise ValueError("input map payload must be a mapping")

        raw_actions = data.get("actions", {})
        if not isinstance(raw_actions, Mapping):
            raise ValueError("'actions' must be a mapping")
        parsed_actions: dict[str, list[InputBinding]] = {}
        for name, raw_list in raw_actions.items():
            if (
                not isinstance(name, str)
                or not isinstance(raw_list, Sequence)
                or isinstance(raw_list, (str, bytes))
            ):
                raise ValueError(f"invalid bindings list for action {name!r}")
            parsed_actions[name] = [binding_from_dict(entry) for entry in raw_list]

        raw_axes = data.get("axes", {})
        if not isinstance(raw_axes, Mapping):
            raise ValueError("'axes' must be a mapping")
        parsed_axes: dict[
            str, tuple[tuple[InputBinding, ...], tuple[InputBinding, ...]]
        ] = {}
        for name, spec in raw_axes.items():
            if not isinstance(name, str) or not isinstance(spec, Mapping):
                raise ValueError(f"invalid axis spec for {name!r}")
            neg_raw = spec.get("negative", ())
            pos_raw = spec.get("positive", ())
            if not isinstance(neg_raw, Sequence) or isinstance(neg_raw, (str, bytes)):
                raise ValueError(f"invalid 'negative' bindings for axis {name!r}")
            if not isinstance(pos_raw, Sequence) or isinstance(pos_raw, (str, bytes)):
                raise ValueError(f"invalid 'positive' bindings for axis {name!r}")
            parsed_axes[name] = (
                tuple(binding_from_dict(entry) for entry in neg_raw),
                tuple(binding_from_dict(entry) for entry in pos_raw),
            )

        if replace:
            self._bindings.clear()
            self.actions.clear()
            self._axes.clear()
            self._unified_axes.clear()
            self._prev_analog_down.clear()

        for name, bindings in parsed_actions.items():
            self.bind(name, *bindings)
        for name, (neg, pos) in parsed_axes.items():
            self._unified_axes[name] = (neg, pos)
