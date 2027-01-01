"""Fail-fast configuration loader for plyunit-build.json."""

from __future__ import annotations

import json
import os
import re
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Literal, get_args

from plyunit_build._defaults import VALID_FEATURES
from plyunit_build.exceptions import ConfigError

CONFIG_FILENAME = "plyunit-build.json"
SCHEMA_FILENAME = "plyunit-build.schema.json"

type AssetsMode = Literal["pak", "folder"]
type BuildMode = Literal["standalone", "onefile", "accelerated", "module"]
type Compiler = Literal["auto", "msvc", "mingw64", "gcc", "clang"]
type LtoMode = Literal["auto", "yes", "no"]
type CompressionCodec = Literal["none", "zlib", "zstd"]
type EncryptionMode = Literal["none", "xor", "aes256gcm"]

VALID_ASSETS_MODES: frozenset[AssetsMode] = frozenset(get_args(AssetsMode.__value__))
VALID_MODES: frozenset[BuildMode] = frozenset(get_args(BuildMode.__value__))
VALID_COMPILERS: frozenset[Compiler] = frozenset(get_args(Compiler.__value__))
VALID_LTO: frozenset[LtoMode] = frozenset(get_args(LtoMode.__value__))
VALID_COMPRESSIONS: frozenset[CompressionCodec] = frozenset(
    get_args(CompressionCodec.__value__)
)
VALID_ENCRYPTIONS: frozenset[EncryptionMode] = frozenset(
    get_args(EncryptionMode.__value__)
)
FORBIDDEN_SECRET_KEYS = frozenset({"key", "xor_key", "secret", "encryption_key"})
_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(slots=True)
class BuildConfig:
    """Explicit build configuration eliminating hardcoded Nuitka/project flags."""

    entry: str = "main.py"
    entry_callable: str = "main"
    assets_mode: AssetsMode = "pak"
    assets_dir: str = "data"
    assets_exclude: list[str] = field(default_factory=list)
    output_dir: str = "dist"
    output_name: str = ""
    pak_name: str = "data.pak"

    mode: BuildMode = "standalone"
    compiler: Compiler = "auto"
    jobs: int = 0
    lto: LtoMode = "auto"
    console: bool = True
    icon: str = ""
    remove_output: bool = True
    assume_yes_for_downloads: bool = True

    include_packages: list[str] = field(default_factory=list)
    include_modules: list[str] = field(default_factory=list)
    features: list[str] = field(default_factory=list)
    exclude_defaults: bool = True
    nofollow_imports: list[str] = field(default_factory=list)
    enable_plugins: list[str] = field(default_factory=list)
    disable_plugins: list[str] = field(default_factory=list)

    product_name: str = ""
    company_name: str = ""
    file_version: str = ""
    file_description: str = ""

    onefile_tempdir_spec: str = ""
    onefile_no_compression: bool = False

    compression: CompressionCodec = "zlib"
    compression_level: int = 6
    encryption: EncryptionMode = "none"
    verify_crc: bool = True
    verify_toc_hash: bool = True
    max_entry_size_mb: int = 128

    nuitka_args: list[str] = field(default_factory=list)


_FIELD_TYPES: dict[str, type] = {
    "entry": str,
    "entry_callable": str,
    "assets_mode": str,
    "assets_dir": str,
    "assets_exclude": list,
    "output_dir": str,
    "output_name": str,
    "pak_name": str,
    "mode": str,
    "compiler": str,
    "jobs": int,
    "lto": str,
    "console": bool,
    "icon": str,
    "remove_output": bool,
    "assume_yes_for_downloads": bool,
    "include_packages": list,
    "include_modules": list,
    "features": list,
    "exclude_defaults": bool,
    "nofollow_imports": list,
    "enable_plugins": list,
    "disable_plugins": list,
    "product_name": str,
    "company_name": str,
    "file_version": str,
    "file_description": str,
    "onefile_tempdir_spec": str,
    "onefile_no_compression": bool,
    "compression": str,
    "compression_level": int,
    "encryption": str,
    "verify_crc": bool,
    "verify_toc_hash": bool,
    "max_entry_size_mb": int,
    "nuitka_args": list,
}

_KNOWN_KEYS = frozenset(f.name for f in fields(BuildConfig))


def validate_config(cfg: BuildConfig, project_dir: Path | None = None) -> None:
    """Validate BuildConfig values fail-fast."""
    if not cfg.entry.endswith(".py"):
        raise ConfigError(f"'entry' must be a .py file, got: {cfg.entry!r}")
    if not _IDENT_RE.match(cfg.entry_callable):
        raise ConfigError(f"Invalid 'entry_callable': {cfg.entry_callable!r}")
    if cfg.assets_mode not in VALID_ASSETS_MODES:
        raise ConfigError(
            f"Invalid 'assets_mode': {cfg.assets_mode!r} "
            f"(expected {sorted(VALID_ASSETS_MODES)})"
        )
    if not cfg.assets_dir:
        raise ConfigError("'assets_dir' must be non-empty")
    if cfg.assets_mode == "pak" and (
        not cfg.pak_name
        or cfg.pak_name in (".", "..")
        or "/" in cfg.pak_name
        or "\\" in cfg.pak_name
    ):
        raise ConfigError(f"'pak_name' must be a filename, got: {cfg.pak_name!r}")
    if cfg.mode not in VALID_MODES:
        raise ConfigError(
            f"Invalid 'mode': {cfg.mode!r} (expected {sorted(VALID_MODES)})"
        )
    if cfg.compiler not in VALID_COMPILERS:
        raise ConfigError(
            f"Invalid 'compiler': {cfg.compiler!r} (expected {sorted(VALID_COMPILERS)})"
        )
    if cfg.lto not in VALID_LTO:
        raise ConfigError(f"Invalid 'lto': {cfg.lto!r} (expected {sorted(VALID_LTO)})")
    if cfg.compression not in VALID_COMPRESSIONS:
        raise ConfigError(f"Invalid 'compression': {cfg.compression!r}")
    if cfg.encryption not in VALID_ENCRYPTIONS:
        raise ConfigError(f"Invalid 'encryption': {cfg.encryption!r}")
    for feat in cfg.features:
        if feat not in VALID_FEATURES:
            raise ConfigError(
                f"Invalid feature {feat!r} (expected {sorted(VALID_FEATURES)})"
            )
    if cfg.jobs < 0:
        raise ConfigError("'jobs' must be >= 0")
    if cfg.max_entry_size_mb <= 0:
        raise ConfigError("'max_entry_size_mb' must be > 0")
    if cfg.compression == "zlib" and not (0 <= cfg.compression_level <= 9):
        raise ConfigError("'compression_level' for zlib must be in 0..9")
    if cfg.compression == "zstd" and not (1 <= cfg.compression_level <= 22):
        raise ConfigError("'compression_level' for zstd must be in 1..22")

    if project_dir is not None:
        project_root = project_dir.resolve()
        entry_path = (project_root / cfg.entry).resolve()
        if not entry_path.is_file():
            raise ConfigError(f"Entry file not found: {entry_path}")
        assets_path = (project_root / cfg.assets_dir).resolve()
        if not assets_path.is_relative_to(project_root):
            raise ConfigError(
                f"'assets_dir' escapes project directory: {cfg.assets_dir!r}"
            )
        if not assets_path.is_dir():
            raise ConfigError(f"Assets directory not found: {assets_path}")
        if cfg.icon:
            icon_path = (project_root / cfg.icon).resolve()
            if not icon_path.is_relative_to(project_root):
                raise ConfigError(f"'icon' escapes project directory: {cfg.icon!r}")
            if not icon_path.is_file():
                raise ConfigError(f"Icon file not found: {icon_path}")


def load_config(
    project_dir: Path, /, *, config_path: Path | None = None
) -> BuildConfig:
    """Load and strictly validate plyunit-build.json (defaults if absent)."""
    target = config_path or (project_dir / CONFIG_FILENAME)
    if not target.is_file():
        if config_path is not None:
            raise ConfigError(f"Config file not found: {target}")
        cfg = BuildConfig()
        validate_config(cfg, project_dir)
        return cfg

    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in {target}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"{target} must contain a JSON object")

    for k in raw:
        if k == "$schema":
            if not isinstance(raw[k], str):
                raise ConfigError("Field '$schema' must be str")
            continue
        if k in FORBIDDEN_SECRET_KEYS:
            raise ConfigError(
                f"Inline secret field {k!r} is forbidden in {target}. "
                "Use PLYUNIT_PAK_KEY env var or --key-file instead."
            )
        if k not in _KNOWN_KEYS:
            raise ConfigError(f"Unknown key {k!r} in {target}")

    values: dict[str, object] = {}
    for k, v in raw.items():
        if k == "$schema":
            continue
        expected = _FIELD_TYPES[k]
        if expected is int and isinstance(v, bool):
            raise ConfigError(f"Field {k!r} must be int, not bool")
        if not isinstance(v, expected):
            raise ConfigError(
                f"Field {k!r} must be {expected.__name__}, got {type(v).__name__}"
            )
        if expected is list and not all(isinstance(item, str) for item in v):
            raise ConfigError(f"Field {k!r} must be a list of strings")
        values[k] = v

    cfg = BuildConfig(**values)  # type: ignore[arg-type]
    validate_config(cfg, project_dir)
    return cfg


_ENUM_FIELDS: dict[str, frozenset[str]] = {
    "assets_mode": VALID_ASSETS_MODES,
    "mode": VALID_MODES,
    "compiler": VALID_COMPILERS,
    "lto": VALID_LTO,
    "compression": VALID_COMPRESSIONS,
    "encryption": VALID_ENCRYPTIONS,
}

_JSON_TYPES: dict[type, str] = {
    str: "string",
    int: "integer",
    bool: "boolean",
    list: "array",
}


def generate_schema() -> dict[str, object]:
    """Generate a Draft-2020-12 JSON Schema directly from BuildConfig."""
    defaults = asdict(BuildConfig())
    properties: dict[str, object] = {
        "$schema": {"type": "string", "description": "JSON Schema URI."},
    }
    for name, py_type in _FIELD_TYPES.items():
        prop: dict[str, object] = {
            "type": _JSON_TYPES[py_type],
            "default": defaults[name],
        }
        if py_type is list:
            if name == "features":
                prop["items"] = {
                    "type": "string",
                    "enum": sorted(VALID_FEATURES),
                }
            else:
                prop["items"] = {"type": "string"}
        if name in _ENUM_FIELDS:
            prop["enum"] = sorted(_ENUM_FIELDS[name])
        if name == "jobs":
            prop["minimum"] = 0
        elif name == "max_entry_size_mb":
            prop["minimum"] = 1
        elif name == "compression_level":
            prop["minimum"] = 0
            prop["maximum"] = 22
        properties[name] = prop
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "plyunit-build.json",
        "description": "Build and .pak archive configuration for plyunit-build.",
        "type": "object",
        "additionalProperties": False,
        "properties": properties,
    }


def init_config(
    project_dir: Path,
    /,
    *,
    force: bool = False,
    with_schema: bool = True,
) -> tuple[Path, Path | None]:
    """Write default plyunit-build.json (and optional JSON Schema) to project_dir."""
    project_dir.mkdir(parents=True, exist_ok=True)
    config_path = project_dir / CONFIG_FILENAME
    if config_path.exists() and not force:
        raise ConfigError(f"{config_path} already exists (use --force to overwrite).")

    data: dict[str, object] = {}
    schema_path: Path | None = None
    if with_schema:
        schema_path = project_dir / SCHEMA_FILENAME
        schema_path.write_text(
            json.dumps(generate_schema(), indent=2) + "\n", encoding="utf-8"
        )
        data["$schema"] = f"./{SCHEMA_FILENAME}"

    data.update(asdict(BuildConfig()))
    config_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return config_path, schema_path


def resolve_pak_key(key_file: Path | None = None) -> bytes | None:
    """Load optional encryption/XOR key from --key-file or PLYUNIT_PAK_KEY."""
    if key_file is not None:
        if not key_file.is_file():
            raise ConfigError(f"Key file not found: {key_file}")
        data = key_file.read_bytes().rstrip(b"\r\n")
        if not data:
            raise ConfigError(f"Key file is empty: {key_file}")
        return data
    env = os.environ.get("PLYUNIT_PAK_KEY")
    return env.encode("utf-8") if env else None
