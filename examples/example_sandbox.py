"""Full plyunit ecosystem showcase — zero external assets required.

Demonstrates the complete modern plyunit architecture in one interactive scene:
- Scene tree: ``Camera2D(NodeUnit)``, ``CanvasLayer``, ``Parallax2D``,
  ``Path2D`` + ``Curve2D``, ``Line2D``, ``VisibleOnScreenNotifier2D``
- Native rendering components: ``NinePatchRenderer``, ``ShapeRenderer``
  (rounded rect, circle, concave ear-clipped polygon, ring), ``Mesh2D``
  (animated wave ribbon), ``TextRenderer`` (via ``Text.shape_for``)
- Physics (Rapier2D): ``PhysicsBody`` + ``PhysicsJoint`` (pin & distance)
- Services: ``UserStorage`` (atomic JSON persistence), ``RenderPipeline``
  (toggleable post-process pass), ``EventBus``, Unified ``Input``
  (keyboard + mouse + wheel + gamepad + touch), ``TweenAnimation``

Controls:
    WASD / Arrows / Gamepad Left Stick : Move player
    Mouse Wheel                        : Zoom camera
    Space / Left Click / Gamepad A     : Save prefs + pulse boost
    P                                  : Toggle RenderPipeline pass
    R                                  : Reset position & zoom
    ESC                                : Quit
"""

from __future__ import annotations

import array
import math
from typing import TYPE_CHECKING

import raylib as rl

import plyunit as pu
from examples._helpers import (
    LAYER_BACKGROUND,
    LAYER_EFFECTS,
    LAYER_UI,
    LAYER_WORLD,
    default_app_config,
    default_graphics_config,
    setup_default_passes,
)

if TYPE_CHECKING:
    from plyunit.handler import RenderTexture, Texture2D

WORLD_W = 1400.0
WORLD_H = 900.0
WINDOW_W = 1280
WINDOW_H = 720

_PANEL_BORDER = 8


def _bake_nine_patch_texture(canvas: pu.Canvas2D) -> Texture2D:
    """Create a crisp 32x32 9-slice panel texture procedurally on the GPU."""

    def _draw(c: pu.Canvas2D) -> None:
        c.draw_rectangle(
            rect=(0, 0, 32, 32),
            color=(18, 24, 38, 230),
            roundness=0.45,
            segments=6,
        )
        c.draw_rectangle(
            rect=(1, 1, 30, 30),
            color=(96, 175, 255, 255),
            outline_only=True,
            thickness=2.0,
            roundness=0.45,
            segments=6,
        )

    return canvas.create_texture(32, 32, _draw, clear_color=(0, 0, 0, 0))


def _bake_parallax_tile(canvas: pu.Canvas2D) -> Texture2D:
    """Create a 160x160 seamless background grid tile."""

    def _draw(c: pu.Canvas2D) -> None:
        c.draw_rectangle(
            rect=(0, 0, 160, 160),
            color=(16, 22, 34, 255),
        )
        for p in range(0, 160, 40):
            c.draw_line(start=(p, 0), end=(p, 160), color=(28, 38, 56, 255))
            c.draw_line(start=(0, p), end=(160, p), color=(28, 38, 56, 255))
        c.draw_circle(center=(24, 36), radius=1.5, color=(130, 170, 255, 160))
        c.draw_circle(center=(112, 92), radius=2.0, color=(255, 210, 130, 140))

    return canvas.create_texture(160, 160, _draw, clear_color=(0, 0, 0, 0))


def _star_points(
    outer_r: float, inner_r: float, spikes: int = 5
) -> tuple[tuple[float, float], ...]:
    pts: list[tuple[float, float]] = []
    for i in range(spikes * 2):
        r = outer_r if i % 2 == 0 else inner_r
        ang = (math.pi * i) / spikes - math.pi * 0.5
        pts.append((math.cos(ang) * r, math.sin(ang) * r))
    return tuple(pts)


class WaveRibbon(pu.NodeUnit):
    """Animated ``Mesh2D`` triangle-strip wave banner."""

    def __init__(self, width: float = 420.0, segments: int = 24) -> None:
        super().__init__(name="WaveRibbon")
        self.layer = LAYER_WORLD - 5
        self._width = width
        self._segments = segments
        self._time = 0.0
        self._positions = self._build_positions(0.0)
        colors = [
            (72, 180, 255, 200) if i % 2 == 0 else (255, 110, 190, 170)
            for i in range((segments + 1) * 2)
        ]
        self._mesh = pu.Mesh2D(
            positions=self._positions,
            colors=colors,
            primitive="triangle_strip",
        )
        self.add_component(self._mesh)

    def _build_positions(self, t: float) -> array.array[float]:
        arr = array.array("f")
        for i in range(self._segments + 1):
            u = i / self._segments
            x = (u - 0.5) * self._width
            wave = math.sin(u * math.tau * 2.0 + t * 2.6) * 18.0
            arr.append(x)
            arr.append(wave - 12.0)
            arr.append(x)
            arr.append(wave + 12.0)
        return arr

    def update(self, dt: float) -> None:
        self._time += dt
        self._positions = self._build_positions(self._time)
        self._mesh.update_positions(self._positions)


class BeaconFollower(pu.NodeUnit):
    """Travels along a ``Path2D`` and tracks camera visibility transitions."""

    def __init__(self, path: pu.Path2D) -> None:
        super().__init__(name="BeaconFollower")
        self.layer = LAYER_WORLD + 2
        self._path = path
        self._dist = 0.0
        self._speed = 110.0
        self.entered_count = 0
        self.exited_count = 0

        self.add_component(
            pu.ShapeRenderer(
                pu.PolygonShapeSpec(points=_star_points(28.0, 12.0, spikes=5)),
                fill_color=(255, 210, 75, 255),
                stroke_color=(255, 245, 200, 255),
                stroke_width=2.5,
            )
        )
        self.notifier = pu.VisibleOnScreenNotifier2D(
            name="BeaconNotifier",
            rect=(-32.0, -32.0, 64.0, 64.0),
            margin=12.0,
        )
        self.notifier.screen_entered.connect(self._on_enter)
        self.notifier.screen_exited.connect(self._on_exit)
        self.attach(self.notifier)

    def _on_enter(self) -> None:
        self.entered_count += 1

    def _on_exit(self) -> None:
        self.exited_count += 1

    def update(self, dt: float) -> None:
        length = self._path.curve.get_baked_length()
        if length <= 0.0:
            return
        self._dist = (self._dist + self._speed * dt) % length
        wx, wy = self._path.sample_world_position(self._dist, cubic=True)
        self.transform.set_position(wx, wy)
        tx, ty = self._path.sample_world_tangent(self._dist)
        self.transform.set_rotation(math.degrees(math.atan2(ty, tx)))


class PlayerAvatar(pu.NodeUnit):
    """Player controlled via Unified ``Input`` with a ``Line2D`` motion trail."""

    def __init__(self, trail: pu.Line2D) -> None:
        super().__init__(name="Player")
        self.layer = LAYER_WORLD + 5
        self.speed = 280.0
        self._boost_timer = 0.0
        self._trail = trail
        self._trail_points: list[tuple[float, float]] = []
        self._trail_accum = 0.0

        self.add_component(
            pu.ShapeRenderer(
                pu.CircleShapeSpec(radius=18.0, segments=28),
                fill_color=(85, 190, 255, 255),
                stroke_color=(220, 245, 255, 255),
                stroke_width=3.0,
            )
        )
        self.ring_node = pu.NodeUnit(name="PlayerRing")
        self.ring_node.layer = LAYER_WORLD + 4
        self.ring_node.add_component(
            pu.ShapeRenderer(
                pu.RingShapeSpec(inner_radius=24.0, outer_radius=29.0, segments=32),
                fill_color=(120, 220, 255, 140),
            )
        )
        self.attach(self.ring_node)

        # Heading indicator rotates separately so the attached Camera2D stays upright.
        self.heading_node = pu.NodeUnit(name="PlayerHeading")
        self.heading_node.layer = LAYER_WORLD + 6
        self.heading_node.add_component(
            pu.ShapeRenderer(
                pu.PolygonShapeSpec(points=((26.0, 0.0), (10.0, -7.0), (10.0, 7.0))),
                fill_color=(255, 240, 140, 255),
            )
        )
        self.attach(self.heading_node)

    def trigger_boost(self) -> None:
        self._boost_timer = 0.35

    def update(self, dt: float) -> None:
        inp: pu.Input = self.one("@Input", scope="global")
        vx, vy = inp.get_vector("move_x", "move_y", normalize=True)
        mult = 1.85 if self._boost_timer > 0.0 else 1.0
        if self._boost_timer > 0.0:
            self._boost_timer = max(0.0, self._boost_timer - dt)

        px, py = self.transform.local.position
        nx = max(32.0, min(WORLD_W - 32.0, px + vx * self.speed * mult * dt))
        ny = max(32.0, min(WORLD_H - 32.0, py + vy * self.speed * mult * dt))
        self.transform.set_position(nx, ny)
        if abs(vx) > 0.05 or abs(vy) > 0.05:
            self.heading_node.transform.set_rotation(math.degrees(math.atan2(vy, vx)))

        self._trail_accum += dt
        if self._trail_accum >= 0.025:
            self._trail_accum = 0.0
            self._trail_points.append((nx, ny))
            if len(self._trail_points) > 28:
                self._trail_points.pop(0)
            self._trail.set_points(self._trail_points)


class HudOverlay(pu.CanvasLayer):
    """Screen-space HUD with ``CanvasLayer``, ``NinePatchRenderer``, and text."""

    def __init__(self, panel_tex: Texture2D) -> None:
        super().__init__(
            name="HUD",
            layer=LAYER_UI,
            pass_name="ui",
            follow_viewport=False,
        )
        panel = pu.NodeUnit(name="HudPanel")
        panel.transform.set_position(16.0, 16.0)
        panel.add_component(
            pu.NinePatchRenderer(
                size=(440.0, 152.0),
                npatch_info=pu.core.types.NPatchInfo(
                    source=(0.0, 0.0, 32.0, 32.0),
                    left=_PANEL_BORDER,
                    top=_PANEL_BORDER,
                    right=_PANEL_BORDER,
                    bottom=_PANEL_BORDER,
                    layout="nine_patch",
                ),
                texture=panel_tex,
            )
        )
        self.attach(panel)

        title_node = pu.NodeUnit(name="HudTitle")
        title_node.layer = 1
        title_node.transform.set_position(16.0, 12.0)
        title_node.add_component(
            pu.TextRenderer(
                "PLYUNIT SANDBOX DEMO",
                font_name="default",
                font_size=18,
                color=(140, 210, 255, 255),
            )
        )
        panel.attach(title_node)

        info_node = pu.NodeUnit(name="HudInfo")
        info_node.layer = 1
        info_node.transform.set_position(16.0, 38.0)
        self.info_text = pu.TextRenderer(
            "",
            font_name="default",
            font_size=13,
            color=(225, 232, 245, 255),
        )
        info_node.add_component(self.info_text)
        panel.attach(info_node)


class MainWorld(pu.SceneUnit):
    """Main world assembling every major plyunit subsystem."""

    def __init__(self, app_ref: SandboxApp) -> None:
        super().__init__(name="MainWorld", tags={"main"}, pass_name="world")
        self._app_ref = app_ref
        self.player: PlayerAvatar | None = None
        self.camera: pu.Camera2D | None = None
        self.beacon: BeaconFollower | None = None
        self.hud: HudOverlay | None = None

    def on_load(self) -> None:
        # 1. Background parallax layer
        bg_tile = _bake_parallax_tile(self._app_ref.canvas)
        self._app_ref.owned_textures.append(bg_tile)
        parallax = pu.Parallax2D(
            name="StarGridParallax",
            scroll_scale=(0.35, 0.35),
            autoscroll=(18.0, 8.0),
            repeat_size=(160.0, 160.0),
            repeat_times=10,
        )
        parallax.layer = LAYER_BACKGROUND
        tile_node = pu.NodeUnit(name="ParallaxTile")
        tile_node.layer = LAYER_BACKGROUND
        tile_node.add_component(pu.SpriteRenderer(texture=bg_tile))
        parallax.attach(tile_node)
        self.root.attach(parallax)

        # 2. World border (rounded ShapeRenderer)
        border = pu.NodeUnit(name="ArenaBorder")
        border.layer = LAYER_BACKGROUND + 5
        border.add_component(
            pu.ShapeRenderer(
                pu.RectShapeSpec(WORLD_W, WORLD_H, roundness=0.04, segments=6),
                stroke_color=(80, 120, 185, 220),
                stroke_width=4.0,
            )
        )
        self.root.attach(border)

        # 3. Animated Mesh2D wave ribbon
        wave = WaveRibbon(width=460.0, segments=26)
        wave.transform.set_position(WORLD_W * 0.5, WORLD_H * 0.72)
        self.root.attach(wave)

        # 4. Path2D + Curve2D + Line2D track visualizer + BeaconFollower + Notifier
        curve = pu.Curve2D(closed=True, bake_interval=6.0)
        cx, cy = WORLD_W * 0.5, WORLD_H * 0.38
        curve.add_point((-260.0, 0.0), in_handle=(0.0, -140.0), out_handle=(0.0, 140.0))
        curve.add_point((0.0, 150.0), in_handle=(-150.0, 0.0), out_handle=(150.0, 0.0))
        curve.add_point((260.0, 0.0), in_handle=(0.0, 140.0), out_handle=(0.0, -140.0))
        curve.add_point((0.0, -150.0), in_handle=(150.0, 0.0), out_handle=(-150.0, 0.0))
        path = pu.Path2D(name="OrbitPath", curve=curve)
        path.transform.set_position(cx, cy)
        self.root.attach(path)

        orbit_line = pu.Line2D(
            name="OrbitVisual",
            points=curve.get_baked_points(),
            width=4.0,
            closed=True,
            joint_mode="round",
            antialiased=True,
            color=(120, 165, 235, 110),
            layer=LAYER_WORLD - 2,
        )
        path.attach(orbit_line)

        beacon = BeaconFollower(path)
        self.root.attach(beacon)
        self.beacon = beacon

        # 5. Physics pendulum with pin & distance PhysicsJoints
        anchor = pu.NodeUnit(name="PendulumAnchor")
        anchor.layer = LAYER_WORLD + 1
        anchor.transform.set_position(WORLD_W * 0.5, WORLD_H * 0.38)
        anchor_body = anchor.add_component(
            pu.PhysicsBody(body_type=pu.BodyType.KINEMATIC)
        )
        anchor_body.add_shape(pu.CircleShape(radius=10.0, friction=0.2))
        anchor.add_component(
            pu.ShapeRenderer(
                pu.CircleShapeSpec(radius=10.0, segments=16),
                fill_color=(240, 100, 120, 255),
            )
        )
        self.root.attach(anchor)

        bob = pu.NodeUnit(name="PendulumBob")
        bob.layer = LAYER_WORLD + 2
        bob.transform.set_position(WORLD_W * 0.5 + 110.0, WORLD_H * 0.38 + 40.0)
        bob_body = bob.add_component(
            pu.PhysicsBody(body_type=pu.BodyType.DYNAMIC, mass=2.0)
        )
        bob_body.add_shape(pu.CircleShape(radius=16.0, friction=0.2))
        bob.add_component(
            pu.ShapeRenderer(
                pu.CircleShapeSpec(radius=16.0, segments=20),
                fill_color=(255, 145, 70, 255),
                stroke_color=(255, 225, 180, 255),
                stroke_width=2.0,
            )
        )
        bob.add_component(
            pu.PhysicsJoint(
                kind="distance",
                target=anchor,
                rest_length=125.0,
                stiffness=26.0,
                damping=2.5,
            )
        )
        self.root.attach(bob)

        # 6. Player + Line2D trail + attached Camera2D(NodeUnit)
        trail = pu.Line2D(
            name="PlayerTrail",
            width=10.0,
            joint_mode="round",
            cap_mode="round",
            antialiased=True,
            gradient=[(80, 190, 255, 0), (1, 230, 255, 220), (140, 230, 255, 220)],
            layer=LAYER_EFFECTS - 5,
        )
        self.root.attach(trail)

        player = PlayerAvatar(trail)
        player.transform.set_position(WORLD_W * 0.5, WORLD_H * 0.55)
        self.root.attach(player)
        self.player = player

        camera = pu.Camera2D(
            name="MainCamera",
            size=(WINDOW_W, WINDOW_H),
            zoom=self._app_ref.saved_zoom,
            current=True,
            position_smoothing_speed=7.5,
            limit_rect=(0.0, 0.0, WORLD_W, WORLD_H),
        )
        player.attach(camera)
        camera.reset_smoothing()
        self.camera = camera

        # 7. CanvasLayer HUD (NinePatchRenderer + TextRenderer)
        panel_tex = _bake_nine_patch_texture(self._app_ref.canvas)
        self._app_ref.owned_textures.append(panel_tex)
        hud = HudOverlay(panel_tex)
        self.root.attach(hud)
        self.hud = hud


class SandboxApp(pu.App):
    """Application wiring all plyunit services together."""

    def on_load(self) -> None:
        self.owned_textures: list[Texture2D] = []
        setup_default_passes(self.renderer)

        # Services
        self.bus = pu.EventBus()
        self.text = pu.Text()
        self.input = pu.Input(emit_to_bus=False)
        self.storage = pu.UserStorage(
            app_name="plyunit_sandbox_example",
            org_name="plyunit",
        )
        self.pipeline = pu.RenderPipeline(size=(WINDOW_W, WINDOW_H))
        self.pipeline_enabled = False
        self._scene_rt: RenderTexture | None = None
        self.saved_zoom = 1.0
        self.save_count = 0
        self._status = "ready"

        # Restore persisted preferences if present
        if self.storage.is_file("prefs.json", area="config"):
            try:
                prefs = self.storage.read_json("prefs.json", area="config")
                z = float(prefs.get("zoom", 1.0))
                self.saved_zoom = max(0.5, min(2.2, z))
                self.save_count = int(prefs.get("saves", 0))
                self._status = f"loaded zoom={self.saved_zoom:.2f}"
            except Exception:
                self._status = "prefs load skipped"

        # Optional RenderPipeline stage (simple custom tint frame overlay)
        self.pipeline.add_stage(
            pu.PipelineStage(
                name="tint_blit",
                custom_draw=self._draw_pipeline_stage,
            )
        )

        # Unified Cross-Device Input Bindings
        self.input.bind_axis(
            "move_x",
            negative=(
                pu.KeyBinding(rl.KEY_A),
                pu.KeyBinding(rl.KEY_LEFT),
                pu.GamepadButtonBinding("dpad_left"),
                pu.GamepadAxisBinding("left_x", direction=-1, threshold=0.2),
            ),
            positive=(
                pu.KeyBinding(rl.KEY_D),
                pu.KeyBinding(rl.KEY_RIGHT),
                pu.GamepadButtonBinding("dpad_right"),
                pu.GamepadAxisBinding("left_x", direction=1, threshold=0.2),
            ),
        )
        self.input.bind_axis(
            "move_y",
            negative=(
                pu.KeyBinding(rl.KEY_W),
                pu.KeyBinding(rl.KEY_UP),
                pu.GamepadButtonBinding("dpad_up"),
                pu.GamepadAxisBinding("left_y", direction=-1, threshold=0.2),
            ),
            positive=(
                pu.KeyBinding(rl.KEY_S),
                pu.KeyBinding(rl.KEY_DOWN),
                pu.GamepadButtonBinding("dpad_down"),
                pu.GamepadAxisBinding("left_y", direction=1, threshold=0.2),
            ),
        )
        self.input.bind(
            "boost_save",
            pu.KeyBinding(rl.KEY_SPACE),
            pu.MouseButtonBinding("left"),
            pu.GamepadButtonBinding("a"),
            pu.TouchBinding(0),
        )
        self.input.bind("zoom_in", pu.MouseWheelBinding(direction=1))
        self.input.bind("zoom_out", pu.MouseWheelBinding(direction=-1))
        self.input.bind("toggle_pipeline", pu.KeyBinding(rl.KEY_P))
        self.input.bind("reset", pu.KeyBinding(rl.KEY_R))
        self.input.bind("quit", pu.KeyBinding(rl.KEY_ESCAPE))

        self.scene = MainWorld(self)
        self.scene_manager.push(self.scene)

    def _draw_pipeline_stage(
        self, src: RenderTexture, size: tuple[float, float]
    ) -> None:
        w, h = size
        rl.DrawTexturePro(
            src.raw_texture,
            (0.0, 0.0, float(src.width), -float(src.height)),
            (0.0, 0.0, w, h),
            (0.0, 0.0),
            0.0,
            (215, 232, 255, 255),
        )
        rl.DrawRectangleLinesEx((4.0, 4.0, w - 8.0, h - 8.0), 4.0, (90, 190, 255, 200))

    def _save_prefs(self) -> None:
        self.save_count += 1
        zoom = self.scene.camera.zoom if self.scene.camera is not None else 1.0
        self.storage.write_json(
            "prefs.json",
            {"zoom": round(zoom, 3), "saves": self.save_count},
            area="config",
            atomic=True,
        )
        self._status = f"saved #{self.save_count} (zoom={zoom:.2f})"

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        if self.input.is_pressed("quit"):
            self.quit()
            return
        if self.input.is_pressed("toggle_pipeline"):
            self.pipeline_enabled = not self.pipeline_enabled
        if self.input.is_pressed("reset") and self.scene.player is not None:
            self.scene.player.transform.set_position(WORLD_W * 0.5, WORLD_H * 0.55)
            if self.scene.camera is not None:
                self.scene.camera.zoom = 1.0
        if self.input.is_pressed("boost_save") and self.scene.player is not None:
            self.scene.player.trigger_boost()
            self._save_prefs()

        if self.scene.camera is not None:
            if self.input.is_pressed("zoom_in"):
                self.scene.camera.zoom = min(2.2, self.scene.camera.zoom + 0.12)
            elif self.input.is_pressed("zoom_out"):
                self.scene.camera.zoom = max(0.5, self.scene.camera.zoom - 0.12)

        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        if self.scene.camera is not None:
            self.scene.camera.update(self.window.unscaled_dt)

        if self.scene.hud is not None and self.scene.beacon is not None:
            cam_zoom = self.scene.camera.zoom if self.scene.camera is not None else 1.0
            dev = self.input.last_device() or "none"
            pipe = "ON" if self.pipeline_enabled else "OFF"
            vis = "IN" if self.scene.beacon.notifier.is_on_screen() else "OUT"
            b = self.scene.beacon
            self.scene.hud.info_text.set_text(
                f"FPS: {self.window.average_fps:.0f} | Zoom: {cam_zoom:.2f}x | "
                f"Device: {dev}\n"
                f"Beacon: {vis} (in={b.entered_count}, out={b.exited_count}) | "
                f"Pipeline: {pipe}\n"
                f"Storage: {self._status}\n"
                "WASD/Stick Move | Wheel Zoom | Space/Click Boost+Save | "
                "P Pipeline | R Reset"
            )

        self.renderer.reset_frame()
        if self.pipeline_enabled:
            if self._scene_rt is None:
                self._scene_rt = self.canvas.load_render_texture(WINDOW_W, WINDOW_H)
            self.canvas.begin_texture_mode(self._scene_rt)
            self.window.clear_background((12, 16, 26, 255))
            self.scene_manager.render(self.renderer)
            self.renderer.flush_all()
            self.canvas.end_texture_mode()

            self.window.begin_drawing()
            self.window.clear_background((12, 16, 26, 255))
            self.pipeline.execute(self._scene_rt, target=None)
            self.window.end_drawing()
        else:
            self.window.begin_drawing()
            self.window.clear_background((12, 16, 26, 255))
            self.scene_manager.render(self.renderer)
            self.renderer.flush_all()
            self.window.end_drawing()

    def on_unload(self) -> None:
        if self._scene_rt is not None:
            self.canvas.unload_render_texture(self._scene_rt)
            self._scene_rt = None
        for tex in self.owned_textures:
            rl.UnloadTexture(tex.raw_texture)
        self.owned_textures.clear()
        self.pipeline.shutdown()


def main() -> None:
    cfg = default_app_config(
        title="plyunit Sandbox",
        window_width=WINDOW_W,
        window_height=WINDOW_H,
        target_fps=60,
        physics=pu.PhysicsConfig(
            gravity=(0.0, 420.0),
            enabled=True,
        ),
        graphics=default_graphics_config(
            virtual_size=(1280, 720),
            scale_mode=pu.ScaleMode.EXPAND,
            stretch_mode=pu.StretchMode.CANVAS_ITEMS,
            texture_filter=rl.TEXTURE_FILTER_POINT,
            vsync=True,
            map_mouse=True,
        ),
    )
    app = pu.init(SandboxApp(), cfg, asset=None, animations=None)
    app.run()


if __name__ == "__main__":
    main()
