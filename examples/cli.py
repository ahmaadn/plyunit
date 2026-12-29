"""CLI launcher for plyunit examples.

Usage (from monorepo root):

    uv run python examples/cli.py --list
    uv run python examples/cli.py --shapes
    uv run python examples/cli.py --example shapes
    uv run plyunit-example --physics
    uv run plyunit-example --physics shapes-gallery
    uv run plyunit-example --physics --list
"""

from __future__ import annotations

import argparse
import importlib
import runpy
import sys
from pathlib import Path

# Ensure monorepo root is on sys.path when invoked as a script path.
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

# flag_name -> import target (module:attr or module path for runpy packages)
# flag is the short CLI name used as --<flag>
EXAMPLES: dict[str, str] = {
    "shapes": "examples.example_shapes:main",
    "ysort": "examples.example_ysort:main",
    "blend-modes": "examples.example_blend_modes:main",
    "shader": "examples.example_shader:main",
    "scissor-camera": "examples.example_scissor_camera:main",
    "render-target": "examples.example_render_target:main",
    "render-pipeline": "examples.example_render_pipeline:main",
    "nine-patch": "examples.example_nine_patch:main",
    "mesh2d": "examples.example_mesh2d:main",
    "shape-component": "examples.example_shape_component:main",
    "canvas-layer": "examples.example_canvas_layer:main",
    "line2d": "examples.example_line2d:main",
    "parallax2d": "examples.example_parallax2d:main",
    "path2d": "examples.example_path2d:main",
    "visibility-notifier": "examples.example_visibility_notifier:main",
    "stencil": "examples.example_stencil:main",
    "streaming-texture": "examples.example_streaming_texture:main",
    "text-font": "examples.test_text_font.main:main",
    "particles": "examples.example_particles:main",
    "input": "examples.input_service:main",
    "event-bus-input": "examples.example_event_bus_input:main",
    "gamepad": "examples.example_gamepad:main",
    "imgui": "examples.example_imgui:main",
    "physics": "examples.physics.runner:main",
    "physics-joints": "examples.example_physics_joints:main",
    "assets": "examples.test_assets:main",
    "texture-atlas": "examples.example_texture_atlas:main",
    "transition-scene": "examples.transition_scene:main",
    "tween": "examples.example_tween:main",
    "window": "examples.example_window:main",
    "sandbox": "examples.example_sandbox:main",
}


def _normalize_name(name: str) -> str:
    return name.strip().lower().replace("_", "-").removeprefix("example-")


def _resolve_target(name: str) -> str:
    key = _normalize_name(name)
    if key not in EXAMPLES:
        known = ", ".join(sorted(EXAMPLES))
        raise SystemExit(f"Unknown example {name!r}. Known: {known}")
    return EXAMPLES[key]


def _run_target(target: str, extra_args: list[str] | None = None) -> None:
    if ":" in target:
        module_name, attr = target.split(":", 1)
        module = importlib.import_module(module_name)
        fn = getattr(module, attr, None)
        if not callable(fn):
            raise SystemExit(f"{target} is not callable")
        if extra_args is not None:
            result = fn(extra_args)
            if isinstance(result, int) and result != 0:
                raise SystemExit(result)
            return
        result = fn()
        if isinstance(result, int) and result != 0:
            raise SystemExit(result)
        return

    # Module without main — execute as __main__
    runpy.run_module(target, run_name="__main__")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plyunit-example",
        description="Run plyunit examples from the monorepo root.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List available example flags",
    )
    parser.add_argument(
        "--example",
        metavar="NAME",
        help="Example short name (e.g. shapes, physics, texture-atlas)",
    )
    for flag in sorted(EXAMPLES):
        parser.add_argument(
            f"--{flag}",
            dest="flag_example",
            action="store_const",
            const=flag,
            help=f"Run example '{flag}'",
        )
    return parser


def main(argv: list[str] | None = None) -> None:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    # When --physics is passed, forward remaining arguments (e.g. scene name
    # or --list) directly to examples.physics.runner:main.
    if "--physics" in raw_argv:
        physics_args = [a for a in raw_argv if a != "--physics"]
        _run_target(EXAMPLES["physics"], physics_args)
        return

    parser = build_parser()
    args, rest = parser.parse_known_args(raw_argv)

    if args.list:
        width = max(len(k) for k in EXAMPLES)
        for name in sorted(EXAMPLES):
            print(f"  --{name:<{width}}  ->  {EXAMPLES[name]}")
        return

    chosen = args.example or args.flag_example
    if not chosen:
        if rest:
            parser.error(f"unrecognized arguments: {' '.join(rest)}")
        parser.print_help()
        raise SystemExit(2)

    key = _normalize_name(chosen)
    target = _resolve_target(key)
    if key == "physics":
        _run_target(target, rest)
        return
    if rest:
        parser.error(f"unrecognized arguments: {' '.join(rest)}")
    _run_target(target)


if __name__ == "__main__":
    main()
