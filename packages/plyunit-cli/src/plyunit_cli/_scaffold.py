"""Project scaffolding for standalone and isolated plyunit projects."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

from plyunit_cli._workspace import BUILD_CONFIG_NAME, CliError

_NAME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
_SUPPORTED_INCLUDES = frozenset({"vfs", "build"})

_DEFAULT_GITIGNORE = """.build/
dist/
logs/
.ply-editor/
__pycache__/
*.py[oc]
imgui.ini
"""

_MINIMAL_BUILD_CONFIG: dict[str, object] = {
    "entry": "main.py",
    "entry_callable": "main",
    "assets_mode": "pak",
    "assets_dir": "data",
    "output_dir": "dist",
    "pak_name": "data.pak",
    "mode": "standalone",
}


def _read_engine_external_deps(repo_root: Path) -> list[str]:
    """Read plyunit's external runtime dependencies (excluding plyunit-native)."""
    pyproject = repo_root / "packages" / "plyunit" / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    raw_deps = data.get("project", {}).get("dependencies", [])
    deps: list[str] = []
    for dep in raw_deps:
        if not isinstance(dep, str):
            continue
        pkg = re.split(r"[<>=!~;\[\s]", dep, maxsplit=1)[0].strip().lower()
        if pkg in {"plyunit-native", "plyunit-vfs"}:
            continue
        deps.append(dep)
    return deps


def _render_pyproject(
    project_name: str,
    repo_root: Path,
    *,
    isolated: bool,
    include_vfs: bool,
    include_build: bool,
) -> str:
    pkg_name = project_name.lower()
    deps: list[str] = []
    sources: list[str] = []
    dev_group = ""

    if isolated:
        deps.extend(_read_engine_external_deps(repo_root))
        if include_build:
            sources.append(
                'plyunit-build = { path = "../../packages/plyunit-build",'
                " editable = true }"
            )
            if not include_vfs:
                sources.append(
                    'plyunit-vfs = { path = "../../packages/plyunit-vfs",'
                    " editable = true }"
                )
            dev_group = '\n[dependency-groups]\ndev = ["plyunit-build"]\n'
    else:
        deps.append("plyunit")
        sources.append('plyunit = { path = "../../packages/plyunit", editable = true }')
        sources.append(
            'plyunit-native = { path = "../../packages/plyunit-native",'
            " editable = true }"
        )
        if include_vfs:
            deps.append("plyunit-vfs")
        if include_vfs or include_build:
            sources.append(
                'plyunit-vfs = { path = "../../packages/plyunit-vfs", editable = true }'
            )
        if include_build:
            sources.append(
                'plyunit-build = { path = "../../packages/plyunit-build",'
                " editable = true }"
            )
            dev_group = '\n[dependency-groups]\ndev = ["plyunit-build"]\n'

    deps_block = "\n".join(f'    "{dep}",' for dep in deps)
    sources_section = ""
    if sources:
        sources_block = "\n".join(sources)
        sources_section = f"\n[tool.uv.sources]\n{sources_block}\n"

    return (
        f"[project]\n"
        f'name = "{pkg_name}"\n'
        f'version = "0.1.0"\n'
        f'description = "{project_name} - a plyunit project"\n'
        f'readme = "README.md"\n'
        f'requires-python = ">=3.13"\n'
        f"dependencies = [\n"
        f"{deps_block}\n"
        f"]\n\n"
        f"# The project itself is plain source code (run via `plyunit-cli run`),\n"
        f"# never built or installed as a package.\n"
        f"[tool.uv]\n"
        f"package = false\n"
        f"{sources_section}"
        f"{dev_group}\n"
        f"[tool.pyrefly]\n"
    )


def _render_main_py(project_name: str, *, isolated: bool) -> str:
    if isolated:
        header = (
            f'"""{project_name} - entrypoint (isolated plyunit setup).\n\n'
            f"Run with:\n\n"
            f"    plyunit-cli run {project_name}\n"
            f'"""\n\n'
            f"import sys\n"
            f"from pathlib import Path\n\n"
            f"# Prefer this project's engine copy at scripts/plyunit over any\n"
            f"# external install.\n"
            f'sys.path.insert(0, str(Path(__file__).resolve().parent / "scripts"))\n\n'
        )
    else:
        header = (
            f'"""{project_name} - entrypoint.\n\n'
            f"Run with:\n\n"
            f"    plyunit-cli run {project_name}\n"
            f'"""\n\n'
        )

    return (
        f"{header}"
        f"import plyunit as pu\n"
        f"from scripts.main_scene import MainScene\n\n\n"
        f"class GameApp(pu.App):\n"
        f"    def on_load(self) -> None:\n"
        f'        self.renderer.create_pass("world", order=0, screen_space=False)\n'
        f"        self.scene_manager.push(MainScene())\n\n"
        f"    def fixed_update(self, dt: float, step: int) -> None:\n"
        f"        # Simulation: drive the scene tree every fixed substep.\n"
        f"        self.scene_manager.update(dt)\n"
        f"        self.scene_manager.apply_pending()\n\n"
        f"    def update(self, dt: float) -> None:\n"
        f"        # Per-frame render pipeline (fully user-owned).\n"
        f"        self.renderer.reset_frame()\n"
        f"        self.window.begin_drawing()\n"
        f"        self.window.clear_background((245, 245, 245, 255))\n"
        f"        self.scene_manager.render(self.renderer)\n"
        f"        self.renderer.flush_all()\n"
        f"        self.window.end_drawing()\n\n\n"
        f"def main() -> None:\n"
        f"    app = pu.init(\n"
        f"        GameApp(),\n"
        f"        pu.AppConfig(\n"
        f'            title="{project_name}",\n'
        f"            window_width=1280,\n"
        f"            window_height=720,\n"
        f'            assets_path="./data",\n'
        f"            target_fps=60,\n"
        f"            fixed_update_hz=60,\n"
        f"            max_frame_delta_time=0.25,\n"
        f"            max_substeps_per_frame=5,\n"
        f'            log_level="INFO",\n'
        f"            graphics=pu.GraphicsConfig(\n"
        f"                display_mode=pu.DisplayMode.WINDOWED,\n"
        f"                scale_mode=pu.ScaleMode.LETTERBOX,\n"
        f"                vsync=True,\n"
        f"                resizable=True,\n"
        f"                letterbox_color=(0, 0, 0, 255),\n"
        f"                map_mouse=True,\n"
        f"            ),\n"
        f"        ),\n"
        f"    )\n"
        f"    app.run()\n\n\n"
        f'if __name__ == "__main__":\n'
        f"    main()\n"
    )


def _render_main_scene(project_name: str) -> str:
    return (
        f'"""Main scene for {project_name}."""\n\n'
        f"import plyunit as pu\n"
        f"from scripts.player import Player\n\n\n"
        f"class MainScene(pu.SceneUnit):\n"
        f"    def __init__(self) -> None:\n"
        f'        super().__init__(name="Main", pass_name="world")\n\n'
        f"    def on_load(self) -> None:\n"
        f"        hero = Player()\n"
        f"        hero.transform.set_position(100.0, 100.0)\n"
        f"        self.root.attach(hero)\n\n"
        f"    def update(self, dt: float) -> None:\n"
        f"        _ = dt  # scene-level logic (optional)\n"
    )


def _render_player(project_name: str) -> str:
    return (
        f'"""Player unit skeleton for {project_name}."""\n\n'
        f"import plyunit as pu\n\n\n"
        f"class Player(pu.NodeUnit):\n"
        f'    """Attach to a scene: scene.root.attach(Player()) in on_load."""\n\n'
        f'    def __init__(self, name: str = "Player") -> None:\n'
        f"        super().__init__(name=name)\n"
    )


def _render_readme(project_name: str, *, isolated: bool) -> str:
    if isolated:
        desc = (
            "A standalone plyunit project (isolated setup: `scripts/plyunit/` holds "
            "an engine copy; `main.py` prefers it over any external install)."
        )
        layout = (
            "`main.py` (entrypoint) - `scripts/` (all Python scripts) - "
            "`scripts/plyunit/` (isolated engine) - `data/` (assets) - "
            "`plyunit-build.json` (project & build config)."
        )
    else:
        desc = (
            "A standalone plyunit project (uses editable local path dependencies "
            "pointing to the parent `plyunit` monorepo)."
        )
        layout = (
            "`main.py` (entrypoint) - `scripts/` (all Python scripts) - "
            "`data/` (assets) - `plyunit-build.json` (project & build config)."
        )

    return (
        f"# {project_name}\n\n"
        f"{desc}\n\n"
        f"Run from anywhere (with `plyunit-cli` installed):\n\n"
        f"    plyunit-cli run {project_name}\n\n"
        f"Or from inside this folder:\n\n"
        f"    plyunit-cli run\n\n"
        f"Layout: {layout}\n\n"
        f"Assets load via `vfs://` (relative to `data/`); `.meta.json` is "
        f"auto-synced in dev mode.\n\n"
        f"Docs: `docs/en/getting-started.md`.\n"
    )


def _copy_clean_tree(src: Path, dst: Path) -> None:
    def _ignore(_dir: str, names: list[str]) -> set[str]:
        return {n for n in names if n == "__pycache__" or n.endswith(".pyc")}

    shutil.copytree(src, dst, ignore=_ignore)


def _init_build_config(
    project_dir: Path,
    repo_root: Path,
    *,
    use_project_env: bool,
) -> None:
    cmd = (
        [
            "uv",
            "run",
            "--no-sync",
            "--directory",
            str(project_dir),
            "plyunit-build",
            "init",
            ".",
            "--force",
        ]
        if use_project_env
        else [
            "uv",
            "run",
            "--no-sync",
            "--project",
            str(repo_root),
            "plyunit-build",
            "init",
            str(project_dir),
            "--force",
        ]
    )
    try:
        result = subprocess.run(cmd, check=False, capture_output=True, text=True)
    except OSError:
        result = None

    if result is not None and result.returncode == 0:
        return

    config_path = project_dir / BUILD_CONFIG_NAME
    config_path.write_text(
        json.dumps(_MINIMAL_BUILD_CONFIG, indent=2) + "\n", encoding="utf-8"
    )


def parse_includes(include_raw: str) -> tuple[bool, bool]:
    """Parse a comma-separated --include option into (include_vfs, include_build)."""
    include_vfs = False
    include_build = False
    if not include_raw:
        return include_vfs, include_build
    for raw_item in include_raw.split(","):
        item = raw_item.strip().lower()
        if not item:
            continue
        if item not in _SUPPORTED_INCLUDES:
            supported = ", ".join(sorted(_SUPPORTED_INCLUDES))
            raise CliError(
                f"Unknown --include package '{item}' (supported: {supported})"
            )
        if item == "vfs":
            include_vfs = True
        elif item == "build":
            include_build = True
    return include_vfs, include_build


def scaffold_project(
    project_name: str,
    repo_root: Path,
    /,
    *,
    isolated: bool = False,
    include_vfs: bool = False,
    include_build: bool = False,
    sync: bool = True,
) -> tuple[Path, list[str]]:
    """Create a standalone project under <repo_root>/projects/<project_name>.

    Returns ``(project_dir, warnings)``.
    """
    if not _NAME_RE.match(project_name):
        raise CliError(
            f"Invalid project name '{project_name}'. "
            "Use letters, digits, '-' and '_'; must start with a letter."
        )

    project_dir = repo_root / "projects" / project_name
    if project_dir.exists():
        raise CliError(f"{project_dir} already exists.")

    warnings: list[str] = []
    (project_dir / "scripts").mkdir(parents=True, exist_ok=True)
    (project_dir / "data").mkdir(parents=True, exist_ok=True)

    try:
        (project_dir / "pyproject.toml").write_text(
            _render_pyproject(
                project_name,
                repo_root,
                isolated=isolated,
                include_vfs=include_vfs,
                include_build=include_build,
            ),
            encoding="utf-8",
        )
        (project_dir / "main.py").write_text(
            _render_main_py(project_name, isolated=isolated), encoding="utf-8"
        )
        (project_dir / "scripts" / "main_scene.py").write_text(
            _render_main_scene(project_name), encoding="utf-8"
        )
        (project_dir / "scripts" / "player.py").write_text(
            _render_player(project_name), encoding="utf-8"
        )
        (project_dir / "scripts" / "__init__.py").write_text("", encoding="utf-8")
        (project_dir / "data" / ".gitkeep").write_text("", encoding="utf-8")
        (project_dir / ".gitignore").write_text(_DEFAULT_GITIGNORE, encoding="utf-8")
        (project_dir / "README.md").write_text(
            _render_readme(project_name, isolated=isolated), encoding="utf-8"
        )

        if isolated:
            engine_src = repo_root / "packages" / "plyunit" / "src" / "plyunit"
            if not engine_src.is_dir():
                raise CliError(
                    f"Engine source not found at {engine_src}. "
                    "Run 'plyunit-cli init' first."
                )
            engine_dst = project_dir / "scripts" / "plyunit"
            _copy_clean_tree(engine_src, engine_dst)
            has_ext = any(
                p.suffix in {".pyd", ".so"} for p in engine_dst.iterdir() if p.is_file()
            )
            if not has_ext:
                warnings.append(
                    "No built native extension (.pyd/.so) found in the engine copy. "
                    "Run ./scripts/build_native_wsl.sh [--rapier] and re-scaffold; "
                    "without it the project fails at Renderer init."
                )
            if include_vfs:
                vfs_src = repo_root / "packages" / "plyunit-vfs" / "src" / "plyunit_vfs"
                if not vfs_src.is_dir():
                    raise CliError(f"plyunit_vfs source not found at {vfs_src}.")
                _copy_clean_tree(vfs_src, project_dir / "scripts" / "plyunit_vfs")

        if sync:
            if shutil.which("uv") is None:
                raise CliError("uv is required on PATH to sync the new project.")
            sync_result = subprocess.run(
                ["uv", "sync", "--directory", str(project_dir)],
                check=False,
            )
            if sync_result.returncode != 0:
                raise CliError(
                    f"uv sync failed for {project_dir} (exit {sync_result.returncode})."
                )

        _init_build_config(
            project_dir,
            repo_root,
            use_project_env=sync and include_build,
        )
    except Exception:
        shutil.rmtree(project_dir, ignore_errors=True)
        raise

    return project_dir, warnings
