"""ply-editor entrypoint.

Run from the monorepo root:

    uv run python projects/ply-editor/main.py
"""

from __future__ import annotations

from pathlib import Path

from app import EditorApp
from imgui_bundle import hello_imgui, imgui

import plyunit
from scripts import constants as const
from scripts.services.assets import Assets


def load_font() -> imgui.ImFont:
    """Load Roboto as the main font, then merge Font Awesome with fixed-width glyphs."""
    # 1) Font utama, tanpa merge
    main_font = hello_imgui.load_font(
        str(const.FONT_PATH), const.FONT_SIZE, hello_imgui.FontLoadingParams()
    )

    # 2) Icon, digabung ke font terakhir dengan config sendiri
    icon_cfg = imgui.ImFontConfig()
    icon_cfg.glyph_min_advance_x = const.FONT_SIZE * 1.25

    icon_params = hello_imgui.FontLoadingParams(
        merge_to_last_font=True,
        inside_assets=True,
        font_config=icon_cfg,
    )

    hello_imgui.load_font(str(const.FONT_ICON_PATH), const.FONT_SIZE, icon_params)

    return main_font


def get_dir(file_path: str, target_dir: str) -> Path:
    return Path(file_path).resolve().parent / target_dir


def main() -> None:
    """Bootstrap and run the editor."""

    app = plyunit.init(
        EditorApp(),
        plyunit.AppConfig(
            title=const.APP_NAME,
            assets_path=get_dir(__file__, "data"),
            window_width=const.WINDOW_WIDTH,
            window_height=const.WINDOW_HEIGHT,
            target_fps=const.FPS,
            fixed_update_hz=60,
            max_frame_delta_time=0.25,
            max_substeps_per_frame=5,
            log_level="DEBUG",
            log_file_path="./logs/editor.log",
            graphics=plyunit.GraphicsConfig(
                display_mode=plyunit.DisplayMode.WINDOWED,
                scale_mode=plyunit.ScaleMode.LETTERBOX,
                vsync=True,
                resizable=True,
                letterbox_color=const.theme_color_u8("dark", "bg"),
                map_mouse=True,
            ),
            imgui=plyunit.ImGuiConfig(
                enabled=True,
                dark_style=True,
                no_ini=True,
            ),
        ),
        asset=lambda app: Assets(),
    )
    app.default_font = load_font()
    app.run()


if __name__ == "__main__":
    main()
