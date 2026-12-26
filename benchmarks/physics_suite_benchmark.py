"""Headless scaling & soak benchmark suite for plyunit Rapier2D physics.

Replaces the old ``examples/physics/runner.py --verify-all`` report generator.

Usage (from monorepo root):

    uv run python benchmarks/physics_suite_benchmark.py
    uv run python benchmarks/physics_suite_benchmark.py --bench native-vs-wrapper
    uv run python benchmarks/physics_suite_benchmark.py --bench body-storm \\
        --report-json physics_suite_benchmark.json
"""

from __future__ import annotations

import argparse
import ctypes
import gc
import json
import math
import os
import platform
import random
import time
from collections.abc import Generator, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any

from benchmarks.report_paths import (
    resolve_report_json_path,
    resolve_report_path,
    write_text_report,
)
from plyunit.core.units.node_unit import NodeUnit
from plyunit.core.units.scene_unit import SceneUnit
from plyunit.native import has_physics, load_physics
from plyunit.services.physics import (
    AABB,
    BodyType,
    BoxShape,
    CircleShape,
    Physics,
    PhysicsBody,
    PhysicsBodyCreateInfo,
    StaticBody,
)

BENCH_CHOICES = (
    "all",
    "body-storm",
    "native-vs-wrapper",
    "query-event-contact",
    "joint-soak",
    "stacking-bridges",
)

_CIRCLE_SPEC = (
    0,
    (0.0, 0.0),
    (8.0, 0.0, 0.0, 0.0, 0.0),
    None,
    False,
    0.4,
    0.0,
    (1, 0xFFFFFFFF, 0),
    False,
    0,
    0,
)
_FLOOR_SPEC = (
    1,
    (0.0, 0.0),
    (1400.0, 24.0, 0.0, 0.0, 0.0),
    None,
    False,
    0.6,
    0.0,
    (1, 0xFFFFFFFF, 0),
    False,
    0,
    0,
)


@dataclass(slots=True)
class MetricRow:
    label: str
    metrics: dict[str, float | int | str | bool]
    note: str = ""


@dataclass(slots=True)
class BenchmarkSection:
    name: str
    title: str
    duration_ms: float
    rows: list[MetricRow] = field(default_factory=list)
    summary: str = ""


@contextmanager
def _isolated_registry() -> Generator[None]:
    import plyunit.core.units.unit as unit_mod
    from plyunit.core.units.unit_registry import UnitRegistry

    prev = unit_mod.units
    unit_mod.units = UnitRegistry()
    try:
        yield
    finally:
        unit_mod.units = prev


def _make_physics(
    *,
    gravity: tuple[float, float] = (0.0, 900.0),
    iterations: int = 4,
) -> Physics:
    return Physics(
        gravity=gravity,
        length_unit=100.0,
        sleep_time_threshold=0.5,
        idle_speed_threshold=10.0,
        iterations=iterations,
        damping=1.0,
    )


def _build_box_arena(
    physics: Physics,
    *,
    width: float = 1280.0,
    height: float = 720.0,
    margin: float = 40.0,
    wall_thickness: float = 40.0,
    friction: float = 0.6,
) -> None:
    floor_y = height - margin
    wall_h = height - margin * 2.0
    floor_w = width - margin * 2.0 + wall_thickness
    specs = (
        ((width * 0.5, floor_y + wall_thickness * 0.5), floor_w, wall_thickness),
        (
            (margin - wall_thickness * 0.5, height * 0.5),
            wall_thickness,
            wall_h + wall_thickness,
        ),
        (
            (width - margin + wall_thickness * 0.5, height * 0.5),
            wall_thickness,
            wall_h + wall_thickness,
        ),
    )
    for pos, w, h in specs:
        physics.add_static(
            StaticBody(
                position=pos,
                shapes=[BoxShape(width=w, height=h, friction=friction)],
            )
        )


def _percentile(values: Sequence[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0.0, min(1.0, q)) * (len(ordered) - 1)
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return ordered[lo]
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (idx - lo)


def _get_rss_kb() -> int:
    if os.name == "nt":

        class _Pmc(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong),
                ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        pmc = _Pmc()
        pmc.cb = ctypes.sizeof(_Pmc)
        psapi = ctypes.WinDLL("psapi")
        kernel32 = ctypes.WinDLL("kernel32")
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(_Pmc),
            ctypes.c_ulong,
        ]
        psapi.GetProcessMemoryInfo.restype = ctypes.c_int
        if psapi.GetProcessMemoryInfo(
            kernel32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb
        ):
            return int(pmc.WorkingSetSize // 1024)
        return 0
    try:
        import resource

        # pyrefly: ignore [missing-attribute]
        return int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    except Exception:
        return 0


def bench_body_storm(stress_level: int, timeout_s: float) -> BenchmarkSection:
    start = time.perf_counter()
    levels = (200, 500, 1000, 2000, 4000, 8000, 16000, 25000)
    cap = 8000 if stress_level <= 1 else min(25000, 8000 * stress_level)
    budget_60 = 16.6
    budget_30 = 33.3
    max_60 = 0
    max_30 = 0
    stop_reason = "completed"
    rows: list[MetricRow] = []

    for n in levels:
        if n > cap:
            stop_reason = f"cap_reached({cap})"
            break
        remaining = timeout_s - (time.perf_counter() - start)
        if remaining <= 0.15:
            stop_reason = f"timeout({timeout_s:.1f}s)"
            break

        rng = random.Random(42)
        physics = _make_physics()
        physics.profile_enabled = True
        try:
            _build_box_arena(physics)
            for i in range(n):
                x = 90.0 + (i % 55) * 20.0 + rng.uniform(-3.0, 3.0)
                y = 60.0 + (i // 55) * 20.0
                if i % 2 == 0:
                    physics.create_body(
                        position=(x, y),
                        body_type=BodyType.DYNAMIC,
                        shapes=[CircleShape(radius=7.0, friction=0.4)],
                        mass=1.0,
                    )
                else:
                    physics.create_body(
                        position=(x, y),
                        body_type=BodyType.DYNAMIC,
                        shapes=[BoxShape(width=14.0, height=14.0, friction=0.5)],
                        mass=1.0,
                    )
            samples_ms: list[float] = []
            t0 = time.perf_counter()
            max_steps = 25 if n <= 4000 else 10
            for _ in range(max_steps):
                if time.perf_counter() - t0 > max(0.5, remaining * 0.7):
                    break
                ts = time.perf_counter()
                physics.step(1.0 / 60.0)
                samples_ms.append((time.perf_counter() - ts) * 1000.0)
            avg_ms = sum(samples_ms) / max(1, len(samples_ms))
            p95_ms = _percentile(samples_ms, 0.95)
            prof = physics.last_step_profile
            if p95_ms <= budget_60:
                max_60 = n
            if p95_ms <= budget_30:
                max_30 = n
            rows.append(
                MetricRow(
                    label=f"storm_{n}",
                    metrics={
                        "bodies": n,
                        "avg_ms": round(avg_ms, 3),
                        "p95_ms": round(p95_ms, 3),
                        "backend_ms": round(prof.backend_step_ms, 3),
                        "dispatch_ms": round(prof.collision_dispatch_ms, 3),
                        "sleeping": prof.sleeping_body_count,
                    },
                )
            )
            if p95_ms > budget_30 * 2.5:
                stop_reason = f"budget_exceeded(p95={p95_ms:.2f}ms@{n})"
                break
        finally:
            physics.clear_statics()
            physics.destroy()

    return BenchmarkSection(
        name="body-storm",
        title="Body Storm Adaptive Ramp",
        duration_ms=(time.perf_counter() - start) * 1000.0,
        rows=rows,
        summary=(
            f"max@60Hz={max_60} (<=16.6ms p95), "
            f"max@30Hz={max_30} (<=33.3ms p95), stop={stop_reason}"
        ),
    )


def _time_native(n: int, steps: int) -> float:
    w = load_physics().NativePhysicsWorld(gravity_x=0.0, gravity_y=900.0)
    w.add_body(1, 2, 600.0, 600.0, 0.0, 0.0, True, 0.0, 0.0, 0.0, [_FLOOR_SPEC])
    for i in range(n):
        x = 60.0 + (i % 50) * 22.0
        y = 40.0 + (i // 50) * 22.0
        w.add_body(10 + i, 0, x, y, 0.0, 1.0, False, 1.0, 0.0, 0.0, [_CIRCLE_SPEC])
    t0 = time.perf_counter()
    for _ in range(steps):
        w.step(1.0 / 60.0)
    return ((time.perf_counter() - t0) * 1000.0) / steps


def _time_bulk(n: int, steps: int) -> float:
    physics = _make_physics()
    try:
        physics.add_static(
            StaticBody(
                position=(600.0, 600.0),
                shapes=[BoxShape(width=1400.0, height=24.0, friction=0.6)],
            )
        )
        for i in range(n):
            x = 60.0 + (i % 50) * 22.0
            y = 40.0 + (i // 50) * 22.0
            physics.create_body(
                position=(x, y),
                body_type=BodyType.DYNAMIC,
                shapes=[CircleShape(radius=8.0, friction=0.4)],
                mass=1.0,
            )
        t0 = time.perf_counter()
        for _ in range(steps):
            physics.step(1.0 / 60.0)
        return ((time.perf_counter() - t0) * 1000.0) / steps
    finally:
        physics.clear_statics()
        physics.destroy()


def _time_component(n: int, steps: int) -> float:
    physics = _make_physics()
    try:
        physics.add_static(
            StaticBody(
                position=(600.0, 600.0),
                shapes=[BoxShape(width=1400.0, height=24.0, friction=0.6)],
            )
        )
        scene = SceneUnit(name="BenchScene")
        for i in range(n):
            node = NodeUnit(name="B")
            node.transform.set_position(60.0 + (i % 50) * 22.0, 40.0 + (i // 50) * 22.0)
            body = node.add_component(PhysicsBody(body_type=BodyType.DYNAMIC, mass=1.0))
            body.add_shape(CircleShape(radius=8.0, friction=0.4))
            scene.root.attach(node)
            body.on_start()
        scene.sync_hierarchy_and_world_transforms()
        t0 = time.perf_counter()
        for _ in range(steps):
            physics.step(1.0 / 60.0)
            scene.sync_hierarchy_and_world_transforms()
        return ((time.perf_counter() - t0) * 1000.0) / steps
    finally:
        physics.clear_statics()
        physics.destroy()


def bench_native_vs_wrapper(stress_level: int, _timeout_s: float) -> BenchmarkSection:
    start = time.perf_counter()
    sizes = (50, 200, 1000, 2500) if stress_level <= 1 else (50, 200, 1000, 2500, 5000)
    rows: list[MetricRow] = []
    with _isolated_registry():
        for n in sizes:
            steps = 20 if n <= 1000 else 10
            ms_nat = _time_native(n, steps)
            ms_bulk = _time_bulk(n, steps)
            ms_comp = _time_component(n, steps)
            rows.append(
                MetricRow(
                    label=f"scale_n{n}",
                    metrics={
                        "n": n,
                        "native_ms": round(ms_nat, 3),
                        "bulk_ms": round(ms_bulk, 3),
                        "component_ms": round(ms_comp, 3),
                        "bulk_vs_native": round(ms_bulk / max(1e-4, ms_nat), 2),
                        "comp_vs_native": round(ms_comp / max(1e-4, ms_nat), 2),
                    },
                )
            )
    return BenchmarkSection(
        name="native-vs-wrapper",
        title="Native vs Bulk Wrapper vs NodeUnit Component Scaling",
        duration_ms=(time.perf_counter() - start) * 1000.0,
        rows=rows,
    )


def bench_query_event_contact(stress_level: int, _timeout_s: float) -> BenchmarkSection:
    start = time.perf_counter()
    sizes = (100, 400, 800) if stress_level <= 1 else (200, 600, 1200)
    q_times: dict[int, float] = {}
    rows: list[MetricRow] = []
    for n in sizes:
        physics = _make_physics(gravity=(0.0, 0.0))
        try:
            infos = [
                PhysicsBodyCreateInfo(
                    position=(float((i % 20) * 10), float((i // 20) * 10)),
                    body_type=BodyType.DYNAMIC,
                    shapes=[CircleShape(radius=14.0, friction=0.0)],
                    mass=1.0,
                    gravity_scale=0.0,
                )
                for i in range(n)
            ]
            t_create = time.perf_counter()
            handles = physics.create_body_batch(infos)
            create_ms = (time.perf_counter() - t_create) * 1000.0

            t_step = time.perf_counter()
            physics.step(1.0 / 60.0)
            step_ms = (time.perf_counter() - t_step) * 1000.0

            t_q = time.perf_counter()
            hits = physics.area_query(AABB(-50.0, -50.0, 500.0, 1000.0))
            q_ms = (time.perf_counter() - t_q) * 1000.0
            q_times[n] = q_ms

            pts = list(physics.iter_contact_points())
            unique_pts = {(round(p[0], 4), round(p[1], 4)) for p in pts}
            dup_count = len(pts) - len(unique_pts)

            t_del = time.perf_counter()
            physics.destroy_body_batch(handles)
            del_ms = (time.perf_counter() - t_del) * 1000.0

            rows.append(
                MetricRow(
                    label=f"cloud_n{n}",
                    metrics={
                        "n": n,
                        "create_ms": round(create_ms, 2),
                        "step_ms": round(step_ms, 2),
                        "area_query_ms": round(q_ms, 3),
                        "hits": len(hits),
                        "contacts": len(pts),
                        "contact_dups": dup_count,
                        "destroy_ms": round(del_ms, 2),
                    },
                )
            )
        finally:
            physics.destroy()

    summary = ""
    if len(sizes) >= 2:
        ratio_n = sizes[-1] / sizes[0]
        ratio_t = q_times[sizes[-1]] / max(1e-4, q_times[sizes[0]])
        summary = f"N grew {ratio_n:.1f}x -> area_query grew {ratio_t:.1f}x"
    return BenchmarkSection(
        name="query-event-contact",
        title="Query, Event & Contact Cloud Storm",
        duration_ms=(time.perf_counter() - start) * 1000.0,
        rows=rows,
        summary=summary,
    )


def bench_joint_soak(stress_level: int, _timeout_s: float) -> BenchmarkSection:
    start = time.perf_counter()
    world = load_physics().NativePhysicsWorld(gravity_x=0.0, gravity_y=900.0)
    pairs = 2500 if stress_level <= 1 else min(40000, 5000 * stress_level)
    gc.collect()
    rss_start = _get_rss_kb()
    t0 = time.perf_counter()
    circle_spec = (
        0,
        (0.0, 0.0),
        (10.0, 0.0, 0.0, 0.0, 0.0),
        None,
        False,
        0.5,
        0.0,
        (1, 0xFFFFFFFF, 0),
        False,
        0,
        0,
    )
    last_joint_id = 0
    for i in range(pairs):
        ha = 1 + i * 2
        hb = 2 + i * 2
        world.add_body(ha, 0, 0.0, 0.0, 0.0, 1.0, False, 1.0, 0.0, 0.0, [circle_spec])
        world.add_body(hb, 0, 30.0, 0.0, 0.0, 1.0, False, 1.0, 0.0, 0.0, [circle_spec])
        last_joint_id = world.add_pin_joint(ha, hb, 0.0, 0.0, 0.0, 0.0)
        world.remove_body(ha)
        world.remove_body(hb)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    gc.collect()
    rss_end = _get_rss_kb()
    world.remove_joint(last_joint_id)
    remaining = world.joint_count()
    return BenchmarkSection(
        name="joint-soak",
        title="Joint Create/Remove Churn & RSS Soak",
        duration_ms=(time.perf_counter() - start) * 1000.0,
        rows=[
            MetricRow(
                label=f"churn_{pairs}_pairs",
                metrics={
                    "pairs": pairs,
                    "elapsed_ms": round(elapsed_ms, 2),
                    "rss_start_kb": rss_start,
                    "rss_end_kb": rss_end,
                    "rss_delta_kb": rss_end - rss_start,
                    "remaining_joints": remaining,
                },
            )
        ],
    )


def bench_stacking_bridges(stress_level: int, _timeout_s: float) -> BenchmarkSection:
    start = time.perf_counter()
    rows: list[MetricRow] = []

    for iters in (1, 4, 8):
        physics = _make_physics(iterations=iters)
        physics.profile_enabled = True
        try:
            _build_box_arena(physics, friction=0.9)
            handles = []
            for row in range(40):
                y = 680.0 - 8.0 - row * 16.0
                handles.append(
                    physics.create_body(
                        position=(640.0, y),
                        body_type=BodyType.DYNAMIC,
                        shapes=[BoxShape(width=28.0, height=16.0, friction=0.8)],
                        mass=1.0,
                    )
                )
            t0 = time.perf_counter()
            for _ in range(180):
                physics.step(1.0 / 60.0)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            max_drift = max(
                abs((physics.get_position(h) or (0.0, 0.0))[0] - 640.0) for h in handles
            )
            rows.append(
                MetricRow(
                    label=f"tower40_it{iters}",
                    metrics={
                        "iterations": iters,
                        "elapsed_180_steps_ms": round(elapsed_ms, 2),
                        "avg_step_ms": round(elapsed_ms / 180.0, 3),
                        "max_x_drift_px": round(max_drift, 2),
                        "sleeping": physics.last_step_profile.sleeping_body_count,
                    },
                )
            )
        finally:
            physics.clear_statics()
            physics.destroy()

    bridge_lengths = (10, 20, 40, 80) if stress_level <= 1 else (20, 40, 80, 120)
    for n in bridge_lengths:
        physics = _make_physics(iterations=4)
        try:
            span = 22.0
            left = physics.create_body(
                position=(0.0, 0.0),
                body_type=BodyType.KINEMATIC,
                shapes=[BoxShape(width=20.0, height=20.0, friction=0.8)],
            )
            right = physics.create_body(
                position=((n + 1) * span, 0.0),
                body_type=BodyType.KINEMATIC,
                shapes=[BoxShape(width=20.0, height=20.0, friction=0.8)],
            )
            prev = left
            for i in range(n):
                plank = physics.create_body(
                    position=((i + 1) * span, 0.0),
                    body_type=BodyType.DYNAMIC,
                    shapes=[BoxShape(width=span * 0.85, height=10.0, friction=0.7)],
                    mass=1.0,
                )
                physics.add_pin_joint(
                    prev, plank, anchor_a=(span * 0.5, 0.0), anchor_b=(-span * 0.5, 0.0)
                )
                prev = plank
            physics.add_pin_joint(
                prev, right, anchor_a=(span * 0.5, 0.0), anchor_b=(-span * 0.5, 0.0)
            )
            physics.create_body(
                position=((n + 1) * span * 0.5, -90.0),
                body_type=BodyType.DYNAMIC,
                shapes=[CircleShape(radius=22.0, friction=0.5)],
                mass=15.0,
            )
            t0 = time.perf_counter()
            for _ in range(180):
                physics.step(1.0 / 60.0)
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            rows.append(
                MetricRow(
                    label=f"bridge_{n}_links",
                    metrics={
                        "links": n,
                        "elapsed_180_steps_ms": round(elapsed_ms, 2),
                        "avg_step_ms": round(elapsed_ms / 180.0, 3),
                    },
                )
            )
        finally:
            physics.destroy()

    return BenchmarkSection(
        name="stacking-bridges",
        title="Stacking Tower & Suspension Bridge Solver Timings",
        duration_ms=(time.perf_counter() - start) * 1000.0,
        rows=rows,
    )


def _format_text(
    sections: Sequence[BenchmarkSection],
    *,
    timestamp: str,
    native_version: str,
    stress_level: int,
) -> str:
    lines = [
        "=== Plyunit Rapier2D Physics Suite Benchmark ===",
        f"timestamp      : {timestamp}",
        f"python         : {platform.python_version()} ({platform.platform()})",
        f"native_physics : {native_version}",
        f"stress_level   : {stress_level}",
        "",
    ]
    for sec in sections:
        lines.append(f"[{sec.name}] {sec.title} ({sec.duration_ms:.1f} ms)")
        for row in sec.rows:
            pairs = ", ".join(f"{k}={v}" for k, v in row.metrics.items())
            lines.append(f"  {row.label:<20} {pairs}")
        if sec.summary:
            lines.append(f"  summary: {sec.summary}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Headless Rapier2D scaling and soak benchmark suite."
    )
    parser.add_argument(
        "--bench",
        choices=BENCH_CHOICES,
        default="all",
        help="Benchmark section to run (default: all)",
    )
    parser.add_argument(
        "--stress",
        type=int,
        default=1,
        help="Intensity multiplier (default: 1)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        help="Soft timeout in seconds for adaptive ramp sections (default: 30)",
    )
    parser.add_argument(
        "--report-file",
        default="",
        help=(
            "Text report path "
            "(default: benchmarks/reports/physics_suite_benchmark_<ts>.txt)"
        ),
    )
    parser.add_argument(
        "--report-json",
        default="",
        help="Optional JSON report path",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not has_physics():
        print("plyunit._native built without --rapier; benchmark skipped.")
        return 1

    stress = max(1, int(args.stress))
    timeout_s = max(2.0, float(args.timeout))
    runners = {
        "body-storm": bench_body_storm,
        "native-vs-wrapper": bench_native_vs_wrapper,
        "query-event-contact": bench_query_event_contact,
        "joint-soak": bench_joint_soak,
        "stacking-bridges": bench_stacking_bridges,
    }
    selected = list(runners.keys()) if args.bench == "all" else [str(args.bench)]
    sections = [runners[name](stress, timeout_s) for name in selected]
    timestamp = datetime.now(UTC).isoformat(timespec="seconds")
    native_ver = load_physics().version()

    report_text = _format_text(
        sections,
        timestamp=timestamp,
        native_version=native_ver,
        stress_level=stress,
    )
    print(report_text, end="")

    report_path = resolve_report_path(
        args.report_file, default_stem="physics_suite_benchmark"
    )
    write_text_report(report_path, report_text)
    print(f"report_file    : {report_path}")

    json_path = resolve_report_json_path(args.report_json, text_report=report_path)
    if json_path is not None:
        payload: dict[str, Any] = {
            "timestamp": timestamp,
            "python": platform.python_version(),
            "platform": platform.platform(),
            "native_version": native_ver,
            "stress_level": stress,
            "sections": [asdict(sec) for sec in sections],
        }
        json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        print(f"report_json    : {json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
