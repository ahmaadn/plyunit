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
from scripts.app.context import Context
from scripts.services.assets import Assets
from scripts.state.settings import UIFontConfig


def load_font(font_cfg: UIFontConfig) -> imgui.ImFont:
    """Load the configured UI font and merge Font Awesome icons."""
    size = float(font_cfg.size)
    main_font = hello_imgui.load_font(
        str(font_cfg.resolve_path()), size, hello_imgui.FontLoadingParams()
    )

    icon_cfg = imgui.ImFontConfig()
    icon_cfg.glyph_min_advance_x = size * font_cfg.icon_advance_scale

    icon_params = hello_imgui.FontLoadingParams(
        merge_to_last_font=True,
        inside_assets=True,
        font_config=icon_cfg,
    )

    hello_imgui.load_font(str(font_cfg.resolve_icon_path()), size, icon_params)

    return main_font


def get_dir(file_path: str, target_dir: str) -> Path:
    return Path(file_path).resolve().parent / target_dir


def main() -> None:
    """Bootstrap and run the editor."""
    global_cfg = Context().load_global_config()

    app = plyunit.init(
        EditorApp(),
        plyunit.AppConfig(
            title=const.APP_NAME,
            assets_path=get_dir(__file__, "data"),
            window_width=global_cfg.window_width,
            window_height=global_cfg.window_height,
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
                letterbox_color=global_cfg.ui.color_u8(global_cfg.theme, "bg"),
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
    app.default_font = load_font(global_cfg.ui.font)
    app.run()


if __name__ == "__main__":
    main()
