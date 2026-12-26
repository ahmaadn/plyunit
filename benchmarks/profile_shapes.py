"""Profiling harness to isolate CPU vs GPU cost in primitive drawing.

Three microbenchmarks:
1. GPU-only: Pre-converted data, measure draw throughput (fill rate)
2. CPU-only: Full pipeline without actual GPU draw (conversion overhead)
3. Full: End-to-end with cProfile hotspot analysis
"""

from __future__ import annotations

import argparse
import cProfile
import gc
import pstats
import random
import sys
import time
from io import StringIO

import raylib as rl

import plyunit as pu
from plyunit.native import load_buffer

SHAPES = 1500
WARMUP_FRAMES = 60
MEASURE_FRAMES = 300


def setup_app():
    """Minimal app setup for profiling."""
    rl.InitWindow(1280, 720, b"Profile Shapes")
    rl.SetTargetFPS(0)  # Uncapped

    try:
        canvas = pu.Canvas2D()
        ubr = pu.UnifiedBufferBatch()
        renderer = pu.Renderer(canvas=canvas, ubr=ubr, max_sprites=4096)
        renderer.create_pass("world", order=0, screen_space=False)
        renderer.init()
    except BaseException:
        rl.CloseWindow()
        raise
    return renderer


def teardown_app(renderer: pu.Renderer) -> None:
    """Release native batch resources before closing their graphics context."""
    try:
        renderer.shutdown()
    finally:
        rl.CloseWindow()


def generate_test_data(n: int):
    """Generate test SoA NativeBuffers."""
    nb = load_buffer().NativeBuffer
    pos = nb.zeros("f32", (n, 2))
    size = nb.zeros("f32", (n, 2))
    rgba = nb.zeros("u8", (n, 4))
    v2 = nb.zeros("f32", (n, 2))
    v3 = nb.zeros("f32", (n, 2))
    for i in range(n):
        px = random.uniform(50.0, 1200.0)
        py = random.uniform(50.0, 1200.0)
        sw = random.uniform(10.0, 30.0)
        sh = random.uniform(10.0, 30.0)
        pos.set_row_2(i, px, py)
        size.set_row_2(i, sw, sh)
        rgba.set_row_4_u8(
            i,
            random.randint(50, 254),
            random.randint(50, 254),
            random.randint(50, 254),
            random.randint(50, 254),
        )
        hw = sw * 0.5
        v2.set_row_2(i, px - hw, py + sh)
        v3.set_row_2(i, px + hw, py + sh)

    return {"pos": pos, "size": size, "rgba": rgba, "v1": pos, "v2": v2, "v3": v3}


def bench_gpu_only(data, renderer):
    """GPU-only: Pre-convert once, then measure raw draw throughput."""
    from plyunit.rendering.canvas import to_color, to_vec2

    # Pre-convert all data once (amortized cost)
    v1_list = [to_vec2(data["v1"][i]) for i in range(SHAPES)]
    v2_list = [to_vec2(data["v2"][i]) for i in range(SHAPES)]
    v3_list = [to_vec2(data["v3"][i]) for i in range(SHAPES)]
    col_list = [to_color(data["rgba"][i]) for i in range(SHAPES)]

    gc.collect()

    # Warmup
    for _ in range(WARMUP_FRAMES):
        rl.BeginDrawing()
        rl.ClearBackground(rl.RAYWHITE)
        for i in range(SHAPES):
            rl.DrawTriangle(v1_list[i], v2_list[i], v3_list[i], col_list[i])
        rl.EndDrawing()

    # Measure
    start = time.perf_counter()
    for _ in range(MEASURE_FRAMES):
        rl.BeginDrawing()
        rl.ClearBackground(rl.RAYWHITE)
        for i in range(SHAPES):
            rl.DrawTriangle(v1_list[i], v2_list[i], v3_list[i], col_list[i])
        rl.EndDrawing()
    elapsed = time.perf_counter() - start

    avg_fps = MEASURE_FRAMES / elapsed
    return {
        "name": "GPU-only (pre-converted)",
        "elapsed": elapsed,
        "frames": MEASURE_FRAMES,
        "avg_fps": avg_fps,
        "ms_per_frame": (elapsed / MEASURE_FRAMES) * 1000,
    }


def bench_cpu_only(data, renderer):
    """CPU-only: Full submit pipeline without actual GPU draw."""
    from plyunit.rendering.canvas import to_color, to_vec2

    gc.collect()

    # Warmup
    for _ in range(WARMUP_FRAMES):
        for i in range(SHAPES):
            to_vec2(data["v1"][i])
            to_vec2(data["v2"][i])
            to_vec2(data["v3"][i])
            to_color(data["rgba"][i])
            # Intentionally skip rl.DrawTriangle

    # Measure
    start = time.perf_counter()
    for _ in range(MEASURE_FRAMES):
        for i in range(SHAPES):
            to_vec2(data["v1"][i])
            to_vec2(data["v2"][i])
            to_vec2(data["v3"][i])
            to_color(data["rgba"][i])
    elapsed = time.perf_counter() - start

    avg_fps = MEASURE_FRAMES / elapsed if elapsed > 0 else 0
    return {
        "name": "CPU-only (convert, no draw)",
        "elapsed": elapsed,
        "frames": MEASURE_FRAMES,
        "avg_fps": avg_fps,
        "ms_per_frame": (elapsed / MEASURE_FRAMES) * 1000,
    }


def _submit_triangles(renderer: pu.Renderer, data) -> None:
    """Queue one frame of custom triangle draws."""
    v1_arr = data["v1"]
    v2_arr = data["v2"]
    v3_arr = data["v3"]
    rgba_arr = data["rgba"]
    for i in range(SHAPES):
        v1, v2, v3, color = v1_arr[i], v2_arr[i], v3_arr[i], rgba_arr[i]
        renderer.render_custom(
            pass_name="world",
            z=0,
            layer=100,
            draw_func=lambda canvas, a=v1, b=v2, c=v3, col=color: canvas.draw_triangle(
                v1=a, v2=b, v3=c, color=col
            ),
        )


def bench_full_pipeline(data, renderer):
    """Full pipeline: queue canvas callbacks, then convert and draw."""
    gc.collect()

    # Warmup
    for _ in range(WARMUP_FRAMES):
        rl.BeginDrawing()
        rl.ClearBackground(rl.RAYWHITE)
        _submit_triangles(renderer, data)
        renderer.flush_all()
        rl.EndDrawing()

    # Measure
    start = time.perf_counter()
    for _ in range(MEASURE_FRAMES):
        rl.BeginDrawing()
        rl.ClearBackground(rl.RAYWHITE)
        _submit_triangles(renderer, data)
        renderer.flush_all()
        rl.EndDrawing()
    elapsed = time.perf_counter() - start

    avg_fps = MEASURE_FRAMES / elapsed
    return {
        "name": "Full pipeline (submit+render)",
        "elapsed": elapsed,
        "frames": MEASURE_FRAMES,
        "avg_fps": avg_fps,
        "ms_per_frame": (elapsed / MEASURE_FRAMES) * 1000,
    }


def run_cprofile_full(data, renderer):
    """Run cProfile on full pipeline and return top hotspots."""
    profiler = cProfile.Profile()

    profiler.enable()
    for _ in range(100):  # Shorter for profiling
        rl.BeginDrawing()
        rl.ClearBackground(rl.RAYWHITE)
        _submit_triangles(renderer, data)
        renderer.flush_all()
        rl.EndDrawing()
    profiler.disable()

    # Extract stats
    stream = StringIO()
    stats = pstats.Stats(profiler, stream=stream)
    stats.strip_dirs()
    stats.sort_stats("cumulative")
    stats.print_stats(30)

    return stream.getvalue()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Profile shape drawing with bounded warmup and measurement frames."
    )
    parser.parse_args(argv)

    print("=== Shapes Drawing Profiler ===")
    print(f"Shapes: {SHAPES}")
    print(f"Warmup: {WARMUP_FRAMES} frames")
    print(f"Measure: {MEASURE_FRAMES} frames")
    print()

    renderer = setup_app()
    try:
        data = generate_test_data(SHAPES)
        # 1. GPU-only (fill rate)
        print("[1/4] Running GPU-only benchmark...")
        result_gpu = bench_gpu_only(data, renderer)
        print(f"  {result_gpu['name']}")
        print(f"    FPS: {result_gpu['avg_fps']:.2f}")
        print(f"    ms/frame: {result_gpu['ms_per_frame']:.2f}")
        print()

        # 2. CPU-only (conversion overhead)
        print("[2/4] Running CPU-only benchmark...")
        result_cpu = bench_cpu_only(data, renderer)
        print(f"  {result_cpu['name']}")
        print(f"    Equiv FPS: {result_cpu['avg_fps']:.2f}")
        print(f"    ms/frame: {result_cpu['ms_per_frame']:.2f}")
        print()

        # 3. Full pipeline
        print("[3/4] Running full pipeline benchmark...")
        result_full = bench_full_pipeline(data, renderer)
        print(f"  {result_full['name']}")
        print(f"    FPS: {result_full['avg_fps']:.2f}")
        print(f"    ms/frame: {result_full['ms_per_frame']:.2f}")
        print()

        # 4. cProfile hotspots
        print("[4/4] Running cProfile analysis...")
        profile_output = run_cprofile_full(data, renderer)
        print("  Top hotspots (cumulative time):")
        print()
        for line in profile_output.split("\n")[:40]:
            if line.strip():
                print(f"    {line}")
        print()

        # Analysis
        print("=== Analysis ===")
        gpu_cost = result_gpu["ms_per_frame"]
        cpu_cost = result_cpu["ms_per_frame"]
        full_cost = result_full["ms_per_frame"]
        overhead = full_cost - gpu_cost

        print(f"GPU draw cost:     {gpu_cost:.2f} ms/frame")
        print(f"CPU convert cost:  {cpu_cost:.2f} ms/frame")
        print(f"Full pipeline:     {full_cost:.2f} ms/frame")
        print(f"Overhead:          {overhead:.2f} ms/frame")
        print()

        if overhead > cpu_cost * 1.5:
            print("Bottleneck: Renderer dispatch/submit overhead")
            print("  -> Native batch submit would help most")
        elif cpu_cost > gpu_cost:
            print("Bottleneck: CPU conversion (buffer->cffi)")
            print("  -> Native conversion or rlgl batch would help")
        else:
            print("Bottleneck: GPU fill rate")
            print("  -> CPU optimization won't help much; GPU-bound")

    finally:
        teardown_app(renderer)

    return 0


if __name__ == "__main__":
    sys.exit(main())
