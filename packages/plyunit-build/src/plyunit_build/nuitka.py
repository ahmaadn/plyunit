"""Nuitka command builder and build orchestrator."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

from plyunit_build._defaults import (
    DEFAULT_NOFOLLOW_IMPORTS,
    DEFAULT_NOINCLUDE_MODES,
    DISTRIBUTION_TO_FEATURE,
    OPTIONAL_FEATURES,
    VALID_FEATURES,
    VFS_OPTIONAL_DEPS,
)
from plyunit_build.codegen import entry_to_module, write_entry_wrapper
from plyunit_build.config import BuildConfig
from plyunit_build.exceptions import BuildError
from plyunit_build.packer import PackResult, pack_directory

_DEP_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:\[([^\]]*)\])?")
_SEP_RE = re.compile(r"[-_.]+")
_UNSAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _normalize_dist_name(name: str) -> str:
    return _SEP_RE.sub("_", name).lower()


def _read_pyproject(project_dir: Path) -> dict[str, object]:
    pyproject_path = project_dir / "pyproject.toml"
    if not pyproject_path.is_file():
        return {}
    try:
        data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def resolve_output_name(project_dir: Path, cfg: BuildConfig) -> str:
    """Resolve the output executable filename from config, pyproject.toml, or folder."""
    if cfg.output_name:
        return cfg.output_name

    raw_name = ""
    pyproject = _read_pyproject(project_dir)
    project_tbl = pyproject.get("project")
    if isinstance(project_tbl, dict):
        name_val = project_tbl.get("name")
        if isinstance(name_val, str) and name_val.strip():
            raw_name = name_val.strip()

    if not raw_name:
        raw_name = project_dir.resolve().name

    sanitized = _UNSAFE_FILENAME_RE.sub("-", raw_name).strip(".-_")
    if not sanitized:
        sanitized = "app"

    if sys.platform == "win32" and not sanitized.lower().endswith(".exe"):
        return f"{sanitized}.exe"
    return sanitized


def detect_project_features(project_dir: Path, cfg: BuildConfig) -> set[str]:
    """Detect enabled optional plyunit features from config and pyproject.toml."""
    enabled: set[str] = set(cfg.features)
    pyproject = _read_pyproject(project_dir)
    project_tbl = pyproject.get("project")
    if not isinstance(project_tbl, dict):
        return enabled

    deps = project_tbl.get("dependencies")
    if not isinstance(deps, list):
        return enabled

    for entry in deps:
        if not isinstance(entry, str):
            continue
        match = _DEP_RE.match(entry)
        if not match:
            continue
        dist_name = _normalize_dist_name(match.group(1))
        extras_raw = match.group(2)
        if dist_name == "plyunit" and extras_raw:
            for extra in extras_raw.split(","):
                norm_extra = _normalize_dist_name(extra.strip())
                if norm_extra == "all":
                    enabled.update(VALID_FEATURES)
                elif norm_extra in VALID_FEATURES:
                    enabled.add(norm_extra)
        elif dist_name in DISTRIBUTION_TO_FEATURE:
            enabled.add(DISTRIBUTION_TO_FEATURE[dist_name])
    return enabled


def _is_overridden(pattern: str, explicit_includes: set[str]) -> bool:
    for inc in explicit_includes:
        if inc == "plyunit":
            continue
        if (
            pattern == inc
            or pattern.startswith(f"{inc}.")
            or inc.startswith(f"{pattern}.")
        ):
            return True
    return False


def resolve_excludes(
    project_dir: Path, cfg: BuildConfig
) -> tuple[list[str], list[str]]:
    """Compute effective (--nofollow-import-to values, --noinclude-*-mode flags)."""
    explicit_includes = set(cfg.include_packages) | set(cfg.include_modules)
    enabled_features = detect_project_features(project_dir, cfg)

    candidates: list[str] = []
    if cfg.exclude_defaults:
        candidates.extend(DEFAULT_NOFOLLOW_IMPORTS)

    for feat, modules in OPTIONAL_FEATURES.items():
        if feat not in enabled_features:
            candidates.extend(modules)

    if cfg.assets_mode != "pak":
        candidates.append("plyunit_vfs")
    if cfg.assets_mode != "pak" or cfg.compression != "zstd":
        candidates.extend(VFS_OPTIONAL_DEPS["zstd"])
    if cfg.assets_mode != "pak" or cfg.encryption != "aes256gcm":
        candidates.extend(VFS_OPTIONAL_DEPS["aes256gcm"])

    nofollow: list[str] = []
    seen: set[str] = set()
    for pat in candidates:
        if pat in seen or _is_overridden(pat, explicit_includes):
            continue
        seen.add(pat)
        nofollow.append(pat)

    for user_pat in cfg.nofollow_imports:
        if user_pat not in seen:
            seen.add(user_pat)
            nofollow.append(user_pat)

    noinclude_flags: list[str] = []
    if cfg.exclude_defaults:
        for mod_name, mode_name in DEFAULT_NOINCLUDE_MODES.items():
            if not _is_overridden(mod_name, explicit_includes):
                noinclude_flags.append(f"--noinclude-{mode_name}-mode=nofollow")

    return nofollow, noinclude_flags


def is_isolated_project(project_dir: Path) -> bool:
    """Return True when the project embeds plyunit at scripts/plyunit/."""
    return (project_dir / "scripts" / "plyunit").is_dir()


def build_nuitka_command(
    project_dir: Path,
    wrapper_path: Path,
    cfg: BuildConfig,
    /,
    *,
    python_exe: str | None = None,
) -> list[str]:
    """Translate BuildConfig explicitly into a Nuitka CLI command."""
    cmd: list[str] = [python_exe or sys.executable, "-m", "nuitka"]

    if cfg.mode == "standalone":
        cmd.append("--standalone")
    elif cfg.mode == "onefile":
        cmd.append("--onefile")
    elif cfg.mode == "module":
        cmd.append("--module")
    # "accelerated" is Nuitka's default mode (no mode flag).

    if cfg.compiler == "msvc":
        cmd.append("--msvc=latest")
    elif cfg.compiler == "mingw64":
        cmd.append("--mingw64")
    elif cfg.compiler == "clang":
        cmd.append("--clang")
    elif cfg.compiler == "gcc":
        cmd.append("--gcc")

    if cfg.jobs > 0:
        cmd.append(f"--jobs={cfg.jobs}")
    if cfg.lto != "auto":
        cmd.append(f"--lto={cfg.lto}")
    if not cfg.console:
        cmd.append("--windows-console-mode=disable")
    if cfg.icon:
        cmd.append(f"--windows-icon-from-ico={(project_dir / cfg.icon).resolve()}")
    if cfg.remove_output:
        cmd.append("--remove-output")
    if cfg.assume_yes_for_downloads:
        cmd.append("--assume-yes-for-downloads")

    out_dir = (project_dir / cfg.output_dir).resolve()
    output_name = resolve_output_name(project_dir, cfg)
    cmd.append(f"--output-dir={out_dir}")
    cmd.append(f"--output-filename={output_name}")
    if cfg.mode == "standalone":
        cmd.append(f"--output-folder-name={Path(output_name).stem}")

    # Always include engine + native C extension + configured entry module.
    # Include plyunit_vfs only when packaging assets as a .pak archive.
    entry_mod = entry_to_module(cfg.entry)
    base_packages = (
        ["plyunit", "plyunit_vfs"] if cfg.assets_mode == "pak" else ["plyunit"]
    )
    packages = list(dict.fromkeys([*base_packages, *cfg.include_packages]))
    modules = list(dict.fromkeys(["plyunit._native", entry_mod, *cfg.include_modules]))
    for pkg in packages:
        cmd.append(f"--include-package={pkg}")
    for mod in modules:
        cmd.append(f"--include-module={mod}")

    nofollow, noinclude_flags = resolve_excludes(project_dir, cfg)
    for nf in nofollow:
        cmd.append(f"--nofollow-import-to={nf}")
    cmd.extend(noinclude_flags)
    for plugin in cfg.enable_plugins:
        cmd.append(f"--enable-plugin={plugin}")
    for plugin in cfg.disable_plugins:
        cmd.append(f"--disable-plugin={plugin}")

    if cfg.product_name:
        cmd.append(f"--product-name={cfg.product_name}")
    if cfg.company_name:
        cmd.append(f"--company-name={cfg.company_name}")
    if cfg.file_version:
        cmd.append(f"--file-version={cfg.file_version}")
    if cfg.file_description:
        cmd.append(f"--file-description={cfg.file_description}")

    if cfg.mode == "onefile":
        if cfg.onefile_tempdir_spec:
            cmd.append(f"--onefile-tempdir-spec={cfg.onefile_tempdir_spec}")
        if cfg.onefile_no_compression:
            cmd.append("--onefile-no-compression")

    cmd.extend(cfg.nuitka_args)
    cmd.append(str(wrapper_path))
    return cmd


def _find_exe_output_dir(
    project_dir: Path, cfg: BuildConfig, wrapper_path: Path
) -> Path:
    out_dir = (project_dir / cfg.output_dir).resolve()
    if cfg.mode == "standalone":
        folder_stem = Path(resolve_output_name(project_dir, cfg)).stem
        named_dist = out_dir / f"{folder_stem}.dist"
        if named_dist.is_dir():
            return named_dist
        fallback_dist = out_dir / f"{wrapper_path.stem}.dist"
        if fallback_dist.is_dir():
            return fallback_dist
    return out_dir


def run_build(
    project_dir: Path,
    cfg: BuildConfig,
    /,
    *,
    key: bytes | None = None,
    dry_run: bool = False,
) -> tuple[PackResult | None, list[str]]:
    """Optionally pack assets, generate wrapper in .build/, and run Nuitka."""
    project_dir = project_dir.resolve()
    isolated = is_isolated_project(project_dir)
    build_dir = project_dir / ".build"
    out_dir = (project_dir / cfg.output_dir).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    pack_result: PackResult | None = None
    pak_path: Path | None = None
    if cfg.assets_mode == "pak":
        pak_path = out_dir / cfg.pak_name
        pack_result = pack_directory(
            project_dir / cfg.assets_dir,
            pak_path,
            compression=cfg.compression,
            compression_level=cfg.compression_level,
            encryption=cfg.encryption,
            key=key,
            verify_toc_hash=cfg.verify_toc_hash,
            exclude=cfg.assets_exclude,
            max_entry_bytes=cfg.max_entry_size_mb * 1024 * 1024,
        )

        if cfg.encryption != "none" and key is not None:
            print(
                f"warning: encryption={cfg.encryption!r} embeds the key into "
                f"{build_dir / '_plyunit_entry.py'} for client-side decryption. "
                "Ensure .build/ stays gitignored; client-side keys are "
                "defense-in-depth, not absolute DRM.",
                file=sys.stderr,
            )

    wrapper_path = write_entry_wrapper(
        build_dir,
        cfg,
        key=None if (dry_run and key is not None) else key,
        isolated=isolated,
    )
    cmd = build_nuitka_command(project_dir, wrapper_path, cfg)

    if not dry_run:
        env = None
        if isolated:
            import os

            env = os.environ.copy()
            scripts_dir = str((project_dir / "scripts").resolve())
            existing = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = (
                f"{scripts_dir}{os.pathsep}{existing}" if existing else scripts_dir
            )
        proc = subprocess.run(cmd, cwd=project_dir, env=env, check=False)
        if proc.returncode != 0:
            raise BuildError(f"Nuitka exited with code {proc.returncode}")

        if pak_path is not None:
            exe_dir = _find_exe_output_dir(project_dir, cfg, wrapper_path)
            if exe_dir != out_dir:
                shutil.copy2(pak_path, exe_dir / cfg.pak_name)

    return pack_result, cmd
