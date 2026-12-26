"""CLI launcher for interactive plyunit physics examples.

Usage (from monorepo root):

    uv run plyunit-example --physics
    uv run plyunit-example --physics shapes-gallery
    uv run plyunit-example --physics --list
    uv run plyunit-example --physics --category collision --list
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from examples.physics._registry import CATEGORIES, by_category, by_slug  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plyunit-example --physics",
        description=(
            "Launch the ImGui physics examples menu or a specific SceneUnit example."
        ),
    )
    parser.add_argument(
        "example",
        nargs="?",
        default=None,
        help=(
            "Optional example slug, category-slug alias, or number "
            "(e.g. sandbox, shapes-gallery, 2)."
        ),
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List available physics examples.",
    )
    parser.add_argument(
        "--category",
        choices=("all", *CATEGORIES),
        default=None,
        help="Filter --list output by category.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list:
        for meta in by_category(args.category):
            print(
                f"  {meta.number:02d}  [{meta.category:<10}]  "
                f"{meta.slug:<24}  {meta.title}"
            )
        return 0

    if args.example is not None:
        try:
            meta = by_slug(args.example)
        except KeyError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        from examples.physics._app import run_physics_examples

        run_physics_examples(initial_slug=meta.slug)
        return 0

    from examples.physics._app import run_physics_examples

    run_physics_examples(initial_slug=None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
