"""``ParticleEmitter`` component emitting into the singleton ``ParticlePool``."""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from plyunit.core.components.component import Component
from plyunit.services.particles import ParticlePool

if TYPE_CHECKING:
    from plyunit.core.types import RectType
    from plyunit.handler import Texture2D


class ParticleEmitter(Component):
    """Component emitter spawning particles into the global ``ParticlePool``."""

    updates = True

    def __init__(
        self,
        behavior: str = "idle",
        *,
        effect: str | None = None,
        offset: tuple[float, float] = (0.0, 0.0),
        rate: float = 0.0,
        playing: bool = False,
        effect_params: Mapping[str, Any] | None = None,
    ) -> None:
        """Initialize the emitter attached to a behavior or composite effect.

        Args:
            behavior: Registered behavior name used by :meth:`emit` /
                :meth:`emit_burst` and continuous emission when ``effect`` is ``None``.
            effect: Optional composite effect recipe name used when playing effects.
            offset: Local offset added to the owning unit's world position.
            rate: Continuous emission rate (particles or effect triggers per second).
            playing: Whether continuous emission runs during :meth:`update`.
            effect_params: Default parameters passed to :meth:`play_effect`.
        """
        super().__init__("ParticleEmitter")
        self.behavior = behavior
        self.effect = effect
        self.offset = (float(offset[0]), float(offset[1]))
        self.rate = float(rate)
        self.playing = playing
        self.effect_params: dict[str, Any] = (
            dict(effect_params) if effect_params else {}
        )
        self._emit_accum = 0.0

    def start(self) -> None:
        """Enable continuous emission in :meth:`update`."""
        self.playing = True

    def stop(self) -> None:
        """Stop continuous emission and clear any fractional accumulator."""
        self.playing = False
        self._emit_accum = 0.0

    def world_origin(self) -> tuple[float, float]:
        """Compute the emitter's world spawn position (unit position + offset)."""
        ox, oy = self.offset
        unit = self.unit
        wx, wy = unit.transform.world.position
        return (float(wx) + ox, float(wy) + oy)

    def emit(
        self,
        *,
        behavior: str | None = None,
        velocity: tuple[float, float] = (0.0, 0.0),
        advance: float = 0.0,
        decay_rate: float = 1.0,
        lifetime: float | None = None,
        size: float | None = None,
        tint: tuple[float, float, float, float] | None = None,
        alpha: float | None = None,
        rotation: float | None = None,
        texture: Texture2D | None = None,
        source_rect: RectType | None = None,
    ) -> bool:
        """Emit a single particle at :meth:`world_origin`."""
        return self.unit.one(ParticlePool).emit(
            behavior=behavior or self.behavior,
            position=self.world_origin(),
            velocity=velocity,
            advance=advance,
            decay_rate=decay_rate,
            lifetime=lifetime,
            size=size,
            tint=tint,
            alpha=alpha,
            rotation=rotation,
            texture=texture,
            source_rect=source_rect,
        )

    def emit_burst(
        self,
        count: int,
        *,
        behavior: str | None = None,
        speed_range: tuple[float, float] = (0.0, 0.0),
        angle_range: tuple[float, float] = (0.0, 360.0),
        spawn_radius: float = 0.0,
        lifetime_range: tuple[float, float] | None = None,
        advance: float = 0.0,
        decay_rate: float = 1.0,
        lifetime: float | None = None,
        size: float | None = None,
        tint: tuple[float, float, float, float] | None = None,
        alpha: float | None = None,
        rotation: float | None = None,
        texture: Texture2D | None = None,
        source_rect: RectType | None = None,
    ) -> int:
        """Emit a burst of ``count`` particles at :meth:`world_origin`."""
        return self.unit.one(ParticlePool).emit_burst(
            count=count,
            behavior=behavior or self.behavior,
            position=self.world_origin(),
            speed_range=speed_range,
            angle_range=angle_range,
            spawn_radius=spawn_radius,
            lifetime_range=lifetime_range,
            advance=advance,
            decay_rate=decay_rate,
            lifetime=lifetime,
            size=size,
            tint=tint,
            alpha=alpha,
            rotation=rotation,
            texture=texture,
            source_rect=source_rect,
        )

    def play_effect(
        self,
        effect_name: str | None = None,
        *,
        params: Mapping[str, Any] | None = None,
    ) -> None:
        """Trigger a composite effect recipe at :meth:`world_origin`."""
        name = effect_name if effect_name is not None else self.effect
        if not name:
            raise ValueError("ParticleEmitter has no effect name configured")
        merged = {**self.effect_params, **(params or {})}
        self.unit.one(ParticlePool).play_effect(
            name, self.world_origin(), params=merged or None
        )

    def update(self, dt: float) -> None:
        """Emit continuous particles based on ``rate`` when :attr:`playing`."""
        if not self.playing or self.rate <= 0.0 or dt <= 0.0:
            return
        self._emit_accum += dt * self.rate
        count = int(self._emit_accum)
        if count <= 0:
            return
        self._emit_accum -= count
        if self.effect is not None:
            for _ in range(count):
                self.play_effect()
        else:
            self.emit_burst(count)
