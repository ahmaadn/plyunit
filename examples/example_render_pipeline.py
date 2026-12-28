"""Multi-pass post-processing showcase using ``RenderPipeline``.

Uses only built-in ``plyunit`` services and nodes (no custom ``ServiceUnit``):
- ``RenderPipeline`` + ``PipelineStage`` (shader stages, ``on_bind`` callbacks,
  ``resolution_scale`` ping-pong targets, and a ``custom_draw`` stage)
- ``Shaders`` (GLSL 330 shader ownership & uniform updates)
- ``Input`` + ``KeyBinding`` (interactive stage toggles & camera nudge)
- ``Text`` (sharp HUD rendered after the pipeline finishes)
- ``SceneUnit``, ``NodeUnit``, ``Camera2D``, ``Canvas2D``

Controls:
    1       Toggle chromatic aberration stage
    2       Toggle half-resolution separable blur (2 ping-pong stages)
    3       Toggle CRT scanlines & vignette stage
    4       Toggle custom_draw frame overlay stage
    SPACE   Bypass / enable entire RenderPipeline
    WASD    Nudge camera offset
    R       Reset stages & camera
    ESC     Quit
"""

from __future__ import annotations

import math

import raylib as rl
from raylib.enums import ShaderUniformDataType

import plyunit as pu
from examples._helpers import (
    LAYER_BACKGROUND,
    LAYER_EFFECTS,
    LAYER_UI,
    LAYER_WORLD,
    default_app_config,
    setup_default_passes,
)
from plyunit import Canvas2D, RenderTexture, Shader

WINDOW_W = 960
WINDOW_H = 540

# Shared GLSL 330 vertex shader (matches raylib's default attributes).
VS_DEFAULT = """#version 330
in vec3 vertexPosition;
in vec2 vertexTexCoord;
in vec4 vertexColor;

out vec2 fragTexCoord;
out vec4 fragColor;

uniform mat4 mvp;

void main()
{
    fragTexCoord = vertexTexCoord;
    fragColor = vertexColor;
    gl_Position = mvp * vec4(vertexPosition, 1.0);
}
"""

# Stage 1: Radial RGB chromatic aberration.
FS_CHROMATIC = """#version 330
in vec2 fragTexCoord;
in vec4 fragColor;

uniform sampler2D texture0;
uniform vec4 colDiffuse;
uniform float strength;
uniform float time;

out vec4 finalColor;

void main()
{
    vec2 uv = fragTexCoord;
    vec2 dir = uv - vec2(0.5);
    float dist = length(dir);
    float pulse = 0.7 + 0.3 * sin(time * 2.4);
    vec2 offset = dir * dist * strength * pulse;

    float r = texture(texture0, uv + offset).r;
    float g = texture(texture0, uv).g;
    float b = texture(texture0, uv - offset).b;
    float a = texture(texture0, uv).a;

    finalColor = vec4(r, g, b, a) * colDiffuse * fragColor;
}
"""

# Stages 2 & 3: Separable 9-tap Gaussian blur (used horizontally then vertically
# at resolution_scale=0.5 to demonstrate ping-pong render targets).
FS_BLUR = """#version 330
in vec2 fragTexCoord;
in vec4 fragColor;

uniform sampler2D texture0;
uniform vec4 colDiffuse;
uniform vec2 stepDir;

out vec4 finalColor;

void main()
{
    vec2 uv = fragTexCoord;
    vec4 sum = texture(texture0, uv) * 0.227027;
    sum += texture(texture0, uv + stepDir * 1.0) * 0.1945946;
    sum += texture(texture0, uv - stepDir * 1.0) * 0.1945946;
    sum += texture(texture0, uv + stepDir * 2.0) * 0.1216216;
    sum += texture(texture0, uv - stepDir * 2.0) * 0.1216216;
    sum += texture(texture0, uv + stepDir * 3.0) * 0.054054;
    sum += texture(texture0, uv - stepDir * 3.0) * 0.054054;
    sum += texture(texture0, uv + stepDir * 4.0) * 0.016216;
    sum += texture(texture0, uv - stepDir * 4.0) * 0.016216;

    finalColor = sum * colDiffuse * fragColor;
}
"""

# Stage 4: Subtle CRT scanlines, warm tint, and soft vignette.
FS_CRT_VIGNETTE = """#version 330
in vec2 fragTexCoord;
in vec4 fragColor;

uniform sampler2D texture0;
uniform vec4 colDiffuse;
uniform vec2 resolution;
uniform float time;

out vec4 finalColor;

void main()
{
    vec2 uv = fragTexCoord;
    vec4 color = texture(texture0, uv);

    // Animated horizontal scanlines
    float scan = sin(uv.y * resolution.y * 1.5 - time * 8.0) * 0.5 + 0.5;
    color.rgb *= mix(0.86, 1.04, scan);

    // Soft radial vignette
    vec2 p = uv - vec2(0.5);
    float vig = 1.0 - smoothstep(0.32, 0.78, length(p));
    color.rgb *= mix(0.45, 1.05, vig);

    // Subtle cool-to-warm contrast curve
    color.rgb = clamp(color.rgb * vec3(1.03, 1.0, 1.06), 0.0, 1.0);

    finalColor = color * colDiffuse * fragColor;
}
"""


class BackgroundGrid(pu.NodeUnit):
    """Animated grid and radial backdrop so post-processing effects read clearly."""

    def __init__(self) -> None:
        super().__init__(name="BackgroundGrid")
        self.layer = LAYER_BACKGROUND
        self.time = 0.0

    def update(self, dt: float) -> None:
        self.time += dt

    def draw(self, canvas: Canvas2D) -> None:
        half_w = 720
        half_h = 460
        step = 48
        drift_x = (self.time * 18.0) % step
        drift_y = (self.time * 10.0) % step

        for gx in range(-half_w, half_w + step, step):
            x = gx + drift_x
            canvas.draw_line(
                start=(x, -half_h),
                end=(x, half_h),
                color=(36, 52, 82, 140),
                thickness=1.0,
            )
        for gy in range(-half_h, half_h + step, step):
            y = gy + drift_y
            canvas.draw_line(
                start=(-half_w, y),
                end=(half_w, y),
                color=(36, 52, 82, 140),
                thickness=1.0,
            )

        # Center glowing rings
        for i in range(3):
            radius = 95.0 + i * 68.0 + math.sin(self.time * 1.6 + i) * 8.0
            canvas.draw_ring(
                center=(0.0, 0.0),
                inner_radius=radius - 2.0,
                outer_radius=radius + 2.0,
                segments=48,
                color=(70 + i * 35, 160 + i * 20, 255, 95),
            )


class OrbitCluster(pu.NodeUnit):
    """Bright geometric shapes orbiting the world origin."""

    def __init__(self) -> None:
        super().__init__(name="OrbitCluster")
        self.layer = LAYER_WORLD
        self.time = 0.0
        self._orbs: list[tuple[float, float, float, tuple[int, int, int, int]]] = [
            (130.0, 1.1, 22.0, (255, 92, 138, 255)),
            (130.0, 1.1, 22.0, (80, 220, 255, 255)),
            (210.0, -0.7, 16.0, (255, 214, 90, 255)),
            (210.0, -0.7, 16.0, (120, 255, 168, 255)),
            (210.0, -0.7, 16.0, (186, 128, 255, 255)),
        ]

    def update(self, dt: float) -> None:
        self.time += dt

    def draw(self, canvas: Canvas2D) -> None:
        # Pulsing center diamond / hexagon
        pulse = 1.0 + 0.12 * math.sin(self.time * 3.0)
        canvas.draw_poly(
            center=(0.0, 0.0),
            sides=6,
            radius=58.0 * pulse,
            rotation=self.time * 28.0,
            color=(64, 196, 255, 230),
        )
        canvas.draw_poly(
            center=(0.0, 0.0),
            sides=6,
            radius=38.0 * pulse,
            rotation=-self.time * 42.0,
            color=(255, 255, 255, 240),
        )

        # Orbiting circles and connector spokes
        count = len(self._orbs)
        for i, (dist, speed, radius, color) in enumerate(self._orbs):
            phase = (i / count) * math.tau
            angle = self.time * speed + phase
            x = math.cos(angle) * dist
            y = math.sin(angle) * (dist * 0.62)

            canvas.draw_line(
                start=(0.0, 0.0),
                end=(x, y),
                color=(color[0], color[1], color[2], 120),
                thickness=2.0,
            )
            # Soft outer halo
            canvas.draw_circle(
                center=(x, y),
                radius=radius * 1.45,
                color=(color[0], color[1], color[2], 65),
            )
            canvas.draw_circle(center=(x, y), radius=radius, color=color)
            canvas.draw_circle(
                center=(x - radius * 0.28, y - radius * 0.28),
                radius=radius * 0.3,
                color=(255, 255, 255, 200),
            )


class ColorBars(pu.NodeUnit):
    """High-contrast vertical bars on the sides to accentuate chromatic split & blur."""

    def __init__(self) -> None:
        super().__init__(name="ColorBars")
        self.layer = LAYER_EFFECTS
        self.time = 0.0

    def update(self, dt: float) -> None:
        self.time += dt

    def draw(self, canvas: Canvas2D) -> None:
        palette = [
            (255, 85, 110, 255),
            (255, 195, 70, 255),
            (90, 245, 165, 255),
            (75, 195, 255, 255),
        ]
        for side in (-1.0, 1.0):
            base_x = side * 340.0
            for idx, col in enumerate(palette):
                h = 70.0 + 45.0 * math.sin(self.time * 2.5 + idx * 0.9 + side)
                x = base_x + (idx - 1.5) * 18.0
                canvas.draw_rectangle(
                    rect=(x - 6.0, -h * 0.5, 12.0, h),
                    color=col,
                    roundness=0.4,
                    segments=4,
                )


class ShowcaseScene(pu.SceneUnit):
    """Main world scene rendered into the pipeline source RenderTexture."""

    def __init__(self) -> None:
        super().__init__("Showcase", tags={"main"}, pass_name="world")
        self.camera: pu.Camera2D | None = None

    def on_load(self) -> None:
        self.root.attach(BackgroundGrid())
        self.root.attach(OrbitCluster())
        self.root.attach(ColorBars())

        self.camera = pu.Camera2D(
            name="MainCamera",
            size=(WINDOW_W, WINDOW_H),
            current=True,
            position_smoothing_speed=8.0,
        )
        self.root.attach(self.camera)
        self.camera.transform.set_position(0.0, 0.0)
        self.camera.reset_smoothing()


class RenderPipelineApp(pu.App):
    """Demonstrates multi-pass post-processing using built-in services only."""

    def on_load(self) -> None:
        setup_default_passes(self.renderer)

        # Built-in services only (no custom ServiceUnit).
        self.shaders = pu.Shaders()
        self.pipeline = pu.RenderPipeline(size=(WINDOW_W, WINDOW_H))
        self.input = pu.Input(emit_to_bus=False)
        self.text = pu.Text()
        self.text.set_template("hud", "default", size=15)
        self.text["hud"]

        # Input bindings for interactive stage toggles and camera control.
        self.input.bind("toggle_chromatic", pu.KeyBinding(rl.KEY_ONE))
        self.input.bind("toggle_blur", pu.KeyBinding(rl.KEY_TWO))
        self.input.bind("toggle_crt", pu.KeyBinding(rl.KEY_THREE))
        self.input.bind("toggle_frame", pu.KeyBinding(rl.KEY_FOUR))
        self.input.bind("toggle_bypass", pu.KeyBinding(rl.KEY_SPACE))
        self.input.bind("reset", pu.KeyBinding(rl.KEY_R))
        self.input.bind("quit", pu.KeyBinding(rl.KEY_ESCAPE))
        self.input.bind_axis(
            "cam_x",
            negative=(pu.KeyBinding(rl.KEY_A), pu.KeyBinding(rl.KEY_LEFT)),
            positive=(pu.KeyBinding(rl.KEY_D), pu.KeyBinding(rl.KEY_RIGHT)),
        )
        self.input.bind_axis(
            "cam_y",
            negative=(pu.KeyBinding(rl.KEY_W), pu.KeyBinding(rl.KEY_UP)),
            positive=(pu.KeyBinding(rl.KEY_S), pu.KeyBinding(rl.KEY_DOWN)),
        )

        # State
        self._time = 0.0
        self._bypass = False
        self._scene_rt: RenderTexture | None = None

        # Compile post-processing shaders owned by the Shaders service.
        self._sh_chromatic = self.shaders.load_from_memory(VS_DEFAULT, FS_CHROMATIC)
        self._sh_blur = self.shaders.load_from_memory(VS_DEFAULT, FS_BLUR)
        self._sh_crt = self.shaders.load_from_memory(VS_DEFAULT, FS_CRT_VIGNETTE)

        # Register multi-pass stages on RenderPipeline.
        # Notice how blur_h and blur_v share the half-res ping-pong pair automatically.
        self.pipeline.add_stage(
            pu.PipelineStage(
                name="chromatic",
                shader=self._sh_chromatic,
                enabled=True,
                on_bind=self._bind_chromatic,
            )
        )
        self.pipeline.add_stage(
            pu.PipelineStage(
                name="blur_h",
                shader=self._sh_blur,
                enabled=False,
                resolution_scale=0.5,
                on_bind=self._bind_blur_h,
            )
        )
        self.pipeline.add_stage(
            pu.PipelineStage(
                name="blur_v",
                shader=self._sh_blur,
                enabled=False,
                resolution_scale=0.5,
                on_bind=self._bind_blur_v,
            )
        )
        self.pipeline.add_stage(
            pu.PipelineStage(
                name="crt_vignette",
                shader=self._sh_crt,
                enabled=True,
                on_bind=self._bind_crt,
            )
        )
        self.pipeline.add_stage(
            pu.PipelineStage(
                name="frame_overlay",
                custom_draw=self._draw_frame_overlay,
                enabled=True,
            )
        )

        self.scene = ShowcaseScene()
        self.scene_manager.push(self.scene)

    def _bind_chromatic(
        self, shader: Shader, src: RenderTexture, size: tuple[float, float]
    ) -> None:
        _ = (src, size)
        self.shaders.set_value(
            shader,
            "strength",
            0.032,
            ShaderUniformDataType.SHADER_UNIFORM_FLOAT,
        )
        self.shaders.set_value(
            shader,
            "time",
            self._time,
            ShaderUniformDataType.SHADER_UNIFORM_FLOAT,
        )

    def _bind_blur_h(
        self, shader: Shader, src: RenderTexture, size: tuple[float, float]
    ) -> None:
        _ = size
        step_x = 1.6 / max(1, src.width)
        self.shaders.set_value(
            shader,
            "stepDir",
            (step_x, 0.0),
            ShaderUniformDataType.SHADER_UNIFORM_VEC2,
        )

    def _bind_blur_v(
        self, shader: Shader, src: RenderTexture, size: tuple[float, float]
    ) -> None:
        _ = size
        step_y = 1.6 / max(1, src.height)
        self.shaders.set_value(
            shader,
            "stepDir",
            (0.0, step_y),
            ShaderUniformDataType.SHADER_UNIFORM_VEC2,
        )

    def _bind_crt(
        self, shader: Shader, src: RenderTexture, size: tuple[float, float]
    ) -> None:
        _ = src
        self.shaders.set_value(
            shader,
            "resolution",
            (size[0], size[1]),
            ShaderUniformDataType.SHADER_UNIFORM_VEC2,
        )
        self.shaders.set_value(
            shader,
            "time",
            self._time,
            ShaderUniformDataType.SHADER_UNIFORM_FLOAT,
        )

    def _draw_frame_overlay(
        self, src: RenderTexture, size: tuple[float, float]
    ) -> None:
        """Custom draw stage: blit source RT and draw crisp corner reticles."""
        w, h = size
        self.canvas.draw_texture(
            texture=src.texture,
            source=(0.0, 0.0, float(src.width), -float(src.height)),
            dest=(0.0, 0.0, w, h),
            tint=(255, 255, 255, 255),
        )
        accent = (100, 210, 255, 210)
        pad = 14.0
        arm = 28.0
        thick = 2.0

        # Outer thin border
        self.canvas.draw_rectangle(
            rect=(pad, pad, w - pad * 2.0, h - pad * 2.0),
            color=(100, 210, 255, 70),
            outline_only=True,
            thickness=1.0,
        )
        # Corner brackets
        corners = [
            ((pad, pad), (pad + arm, pad), (pad, pad + arm)),
            ((w - pad, pad), (w - pad - arm, pad), (w - pad, pad + arm)),
            ((pad, h - pad), (pad + arm, h - pad), (pad, h - pad - arm)),
            (
                (w - pad, h - pad),
                (w - pad - arm, h - pad),
                (w - pad, h - pad - arm),
            ),
        ]
        for corner, horiz, vert in corners:
            self.canvas.draw_line(
                start=corner, end=horiz, color=accent, thickness=thick
            )
            self.canvas.draw_line(start=corner, end=vert, color=accent, thickness=thick)

    def _toggle_stage(self, name: str) -> None:
        stage = self.pipeline.get_stage(name)
        if stage is not None:
            self.pipeline.set_stage_enabled(name, not stage.enabled)

    def _is_enabled(self, name: str) -> bool:
        stage = self.pipeline.get_stage(name)
        return stage is not None and stage.enabled

    def _ensure_scene_rt(self) -> RenderTexture:
        win_w, win_h = self.window.window_size
        win_w = max(1, win_w)
        win_h = max(1, win_h)
        if (win_w, win_h) != self.pipeline.size:
            self.pipeline.resize(win_w, win_h)
            if self._scene_rt is not None:
                self.canvas.unload_render_texture(self._scene_rt)
                self._scene_rt = None
        if self._scene_rt is None:
            self._scene_rt = self.canvas.load_render_texture(win_w, win_h)
        return self._scene_rt

    def _render_hud(self) -> None:
        def tag(name: str) -> str:
            return "ON" if self._is_enabled(name) else "OFF"

        pipe_state = "BYPASSED" if self._bypass else "ACTIVE"
        win_w, win_h = self.window.window_size

        self.text.render(
            f"RenderPipeline Showcase  [{pipe_state}]",
            pos=(26, 22),
            color=(235, 244, 255, 255),
            pass_name="ui",
            font_size=20,
            layer=LAYER_UI,
            screen_space=True,
        )

        lines = [
            f"FPS: {self.window.average_fps:.0f}  |  Size: {win_w}x{win_h}  |  "
            f"Stages: {len(self.pipeline.stages)}",
            f"[1] Chromatic Aberration : {tag('chromatic')}",
            f"[2] Half-Res Blur (2x RT): {tag('blur_h')}  (scale=0.5)",
            f"[3] CRT + Vignette       : {tag('crt_vignette')}",
            f"[4] Frame Overlay (custom): {tag('frame_overlay')}",
            "[SPACE] Bypass All  |  [WASD] Camera  |  [R] Reset  |  [ESC] Quit",
        ]
        self.text.render(
            "\n".join(lines),
            pos=(26, 52),
            color=(180, 205, 235, 240),
            pass_name="ui",
            font_size=15,
            layer=LAYER_UI,
            screen_space=True,
        )

    def fixed_update(self, dt: float, step: int) -> None:
        _ = step
        if self.input.is_pressed("quit"):
            self.quit()
            return
        if self.input.is_pressed("toggle_chromatic"):
            self._toggle_stage("chromatic")
        if self.input.is_pressed("toggle_blur"):
            next_state = not self._is_enabled("blur_h")
            self.pipeline.set_stage_enabled("blur_h", next_state)
            self.pipeline.set_stage_enabled("blur_v", next_state)
        if self.input.is_pressed("toggle_crt"):
            self._toggle_stage("crt_vignette")
        if self.input.is_pressed("toggle_frame"):
            self._toggle_stage("frame_overlay")
        if self.input.is_pressed("toggle_bypass"):
            self._bypass = not self._bypass
        if self.input.is_pressed("reset"):
            self._bypass = False
            self.pipeline.set_stage_enabled("chromatic", True)
            self.pipeline.set_stage_enabled("blur_h", False)
            self.pipeline.set_stage_enabled("blur_v", False)
            self.pipeline.set_stage_enabled("crt_vignette", True)
            self.pipeline.set_stage_enabled("frame_overlay", True)
            if self.scene.camera is not None:
                self.scene.camera.transform.set_position(0.0, 0.0)
                self.scene.camera.reset_smoothing()

        if self.scene.camera is not None:
            dx = self.input.get_axis("cam_x")
            dy = self.input.get_axis("cam_y")
            if dx != 0.0 or dy != 0.0:
                cx, cy = self.scene.camera.transform.local.position
                speed = 260.0
                self.scene.camera.transform.set_position(
                    cx + dx * speed * dt,
                    cy + dy * speed * dt,
                )

        self._time += dt
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        if self.scene.camera is not None:
            self.scene.camera.update(self.window.unscaled_dt)

        scene_rt = self._ensure_scene_rt()

        # 1) Render the world scene offscreen into scene_rt.
        self.renderer.reset_frame()
        self.canvas.begin_texture_mode(scene_rt)
        self.window.clear_background((10, 14, 24, 255))
        self.scene_manager.render(self.renderer)
        self.renderer.flush_all()
        self.canvas.end_texture_mode()

        # 2) Run RenderPipeline onto the window, then draw sharp HUD on top.
        self.window.begin_drawing()
        self.window.clear_background((10, 14, 24, 255))
        if self._bypass:
            w, h = self.pipeline.size
            self.canvas.draw_texture(
                texture=scene_rt.texture,
                source=(0.0, 0.0, float(scene_rt.width), -float(scene_rt.height)),
                dest=(0.0, 0.0, float(w), float(h)),
                tint=(255, 255, 255, 255),
            )
        else:
            self.pipeline.execute(scene_rt, target=None)

        self.renderer.reset_frame()
        self._render_hud()
        self.renderer.flush_all()
        self.window.end_drawing()

    def on_unload(self) -> None:
        if self._scene_rt is not None:
            self.canvas.unload_render_texture(self._scene_rt)
            self._scene_rt = None
        self.pipeline.shutdown()


def main() -> None:
    app = pu.init(
        RenderPipelineApp(),
        default_app_config(
            title="RenderPipeline Example",
            window_width=WINDOW_W,
            window_height=WINDOW_H,
            target_fps=60,
        ),
        asset=None,
        animations=None,
    )
    app.run()


if __name__ == "__main__":
    main()
