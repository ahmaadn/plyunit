"""``ParticleEmitter`` component emitting into the singleton ``ParticlePool``."""

from __future__ import annotations

from typing import Any

from plyunit.core.components.component import Component
from plyunit.services.particles import ParticlePool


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
        pool: ParticlePool | None = None,
        emit_kwargs: dict[str, Any] | None = None,
    ) -> None:
        """Initialize the emitter attached to a behavior or composite effect.

        Args:
            behavior: Registered behavior name used by :meth:`emit` /
                :meth:`emit_burst` and continuous emission when ``effect`` is ``None``.
            effect: Optional composite effect recipe name used when playing effects.
            offset: Local offset added to the owning unit's world position.
            rate: Continuous emission rate (particles or effect triggers per second).
            playing: Whether continuous emission runs during :meth:`update`.
            pool: Optional explicit ``ParticlePool``; resolves ``@ParticlePool``
                from the unit's registry when ``None``.
            emit_kwargs: Default keyword arguments forwarded to ``emit`` /
                ``emit_burst`` / ``play_effect``.
        """
        super().__init__("ParticleEmitter")
        self.behavior = behavior
        self.effect = effect
        self.offset = (float(offset[0]), float(offset[1]))
        self.rate = float(rate)
        self.playing = bool(playing)
        self._pool = pool
        self.emit_kwargs: dict[str, Any] = dict(emit_kwargs) if emit_kwargs else {}
        self._emit_accum = 0.0

    def _resolve_pool(self) -> ParticlePool:
        if self._pool is not None:
            return self._pool
        if self.unit is not None:
            return self.unit.one(ParticlePool)
        raise RuntimeError(
            "ParticleEmitter requires an attached unit or an explicit ParticlePool"
        )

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
        if unit is not None:
            transform = getattr(unit, "transform", None)
            if transform is not None:
                wx, wy = transform.world.position
                return (float(wx) + ox, float(wy) + oy)
        return (ox, oy)

    def emit(
        self,
        *,
        behavior: str | None = None,
        velocity: tuple[float, float] = (0.0, 0.0),
        **kwargs: Any,
    ) -> bool:
        """Emit a single particle at :meth:`world_origin`."""
        pool = self._resolve_pool()
        merged = {**self.emit_kwargs, **kwargs}
        return pool.emit(
            behavior=behavior or self.behavior,
            position=self.world_origin(),
            velocity=velocity,
            **merged,
        )

    def emit_burst(
        self,
        count: int,
        *,
        behavior: str | None = None,
        **kwargs: Any,
    ) -> int:
        """Emit a burst of ``count`` particles at :meth:`world_origin`."""
        pool = self._resolve_pool()
        merged = {**self.emit_kwargs, **kwargs}
        return pool.emit_burst(
            count=count,
            behavior=behavior or self.behavior,
            position=self.world_origin(),
            **merged,
        )

    def play_effect(
        self,
        effect_name: str | None = None,
        **kwargs: Any,
    ) -> None:
        """Trigger a composite effect recipe at :meth:`world_origin`."""
        name = effect_name if effect_name is not None else self.effect
        if not name:
            raise ValueError("ParticleEmitter has no effect name configured")
        pool = self._resolve_pool()
        merged = {**self.emit_kwargs, **kwargs}
        pool.play_effect(name, self.world_origin(), **merged)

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
