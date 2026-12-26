"""Example: PBO double-buffered streaming texture (procedural noise frames).

Requires a live OpenGL context (raylib window). Demonstrates one-frame latency
upload suitable for video / webcam / CPU-generated frames.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING

import plyunit as pu
from examples._helpers import default_app_config

if TYPE_CHECKING:
    from plyunit import StreamingTexture


class StreamingApp(pu.App):
    _stream: StreamingTexture | None = None

    def on_load(self) -> None:
        self._t0 = time.perf_counter()

        if not self.canvas.init_streaming():
            raise RuntimeError("PBO streaming init failed")
        self._w, self._h = 800, 480
        self._stream = self.canvas.create_streaming_texture(
            self._w, self._h, channels=4
        )
        if self._stream is None:
            raise RuntimeError("Failed to allocate the streaming texture")
        self._frame = 0
        # Precompute a padded gradient atlas once so each frame only does
        # 480 slice copies (no per-pixel Python loop).
        self._buf = bytearray(self._w * self._h * 4)
        self._pad = 256
        base_w = self._w + self._pad
        base_h = self._h + self._pad
        self._base_row_bytes = base_w * 4
        self._base = bytearray(base_w * base_h * 4)
        for y in range(base_h):
            g = y & 255
            row_off = y * self._base_row_bytes
            for x in range(base_w):
                i = row_off + x * 4
                self._base[i] = x & 255
                self._base[i + 1] = g
                self._base[i + 2] = ((x + y) >> 1) & 255
                self._base[i + 3] = 255
        self._push_frame(0.0)

    def _push_frame(self, t: float) -> None:
        stream = self._stream
        if stream is None:
            raise RuntimeError("The streaming texture is not available")
        w, h = self._w, self._h
        row_bytes = w * 4
        src_stride = self._base_row_bytes
        dx = int(t * 40.0) & 255
        dy = int(t * 28.0) & 255
        src = memoryview(self._base)
        dst = memoryview(self._buf)
        src_x = dx * 4
        for y in range(h):
            s0 = (y + dy) * src_stride + src_x
            d0 = y * row_bytes
            dst[d0 : d0 + row_bytes] = src[s0 : s0 + row_bytes]
        if not stream.update(self._buf):
            raise RuntimeError("Failed to upload a streaming texture frame")

    def fixed_update(self, dt: float, step: int) -> None:
        _ = dt, step
        self.scene_manager.update(dt)
        self.scene_manager.apply_pending()

    def update(self, dt: float) -> None:
        _ = dt
        self.renderer.reset_frame()
        self.window.begin_drawing()
        self.window.clear_background((12, 14, 24, 255))

        # Immediate Canvas2D drawing — valid inside the drawing block.
        t = time.perf_counter() - self._t0
        self._push_frame(t)
        self._frame += 1

        stream = self._stream
        if stream is None:
            raise RuntimeError("The streaming texture is not available")
        canvas = self.canvas
        canvas.draw_rectangle(rect=(0, 0, 800, 480), color=(16, 18, 28, 255))
        # Scale streaming texture to window.
        canvas.draw_texture(
            texture=stream.texture,
            dest=(40, 60, 720, 360),
            tint=(255, 255, 255, 255),
        )
        canvas.draw_text(
            text=f"StreamingTexture PBO  frame={self._frame}  {self._w}x{self._h}",
            pos=(12, 12),
            font_size=18,
            color=(230, 235, 255, 255),
        )

        self.renderer.flush_all()
        self.window.end_drawing()

    def on_unload(self) -> None:
        stream = self._stream
        if stream is not None:
            self.canvas.destroy_streaming_texture(stream)
            self._stream = None


def main() -> None:
    app = pu.init(
        StreamingApp(),
        default_app_config(
            title="Streaming Texture Example",
            window_width=800,
            window_height=480,
        ),
    )
    app.run()


if __name__ == "__main__":
    main()
