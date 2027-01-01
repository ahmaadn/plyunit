"""Tests for fail-fast plyunit-build.json loader and validator."""

import json
from pathlib import Path

import pytest

from click.testing import CliRunner

from plyunit_build.cli import main as cli_main
from plyunit_build.config import (
    VALID_MODES,
    generate_schema,
    init_config,
    load_config,
)
from plyunit_build.exceptions import ConfigError


def _setup_project(root: Path, entry: str = "app.py", assets: str = "assets") -> Path:
    (root / entry).parent.mkdir(parents=True, exist_ok=True)
    (root / entry).write_text("def run(): pass\n", encoding="utf-8")
    (root / assets).mkdir(parents=True, exist_ok=True)
    return root


def test_load_custom_config(tmp_path: Path) -> None:
    proj = _setup_project(tmp_path, "src/app.py", "res")
    (proj / "plyunit-build.json").write_text(
        json.dumps(
            {
                "entry": "src/app.py",
                "entry_callable": "run",
                "assets_dir": "res",
                "pak_name": "game.pak",
                "mode": "onefile",
                "compiler": "mingw64",
                "lto": "yes",
                "jobs": 4,
                "console": False,
                "include_packages": ["numpy"],
            }
        ),
        encoding="utf-8",
    )
    cfg = load_config(proj)
    assert cfg.entry == "src/app.py"
    assert cfg.entry_callable == "run"
    assert cfg.assets_dir == "res"
    assert cfg.pak_name == "game.pak"
    assert cfg.mode == "onefile"
    assert cfg.compiler == "mingw64"
    assert cfg.lto == "yes"
    assert cfg.jobs == 4
    assert cfg.console is False


def test_rejects_unknown_keys_and_inline_secrets(tmp_path: Path) -> None:
    proj = _setup_project(tmp_path)
    (proj / "plyunit-build.json").write_text('{"typo_flag": true}', encoding="utf-8")
    with pytest.raises(ConfigError, match="Unknown key"):
        load_config(proj)

    (proj / "plyunit-build.json").write_text('{"xor_key": "1234"}', encoding="utf-8")
    with pytest.raises(ConfigError, match="forbidden"):
        load_config(proj)


def test_rejects_invalid_enum_and_bool_as_int(tmp_path: Path) -> None:
    proj = _setup_project(tmp_path)
    (proj / "plyunit-build.json").write_text(
        '{"mode": "bogus"}', encoding="utf-8"
    )
    with pytest.raises(ConfigError, match="Invalid 'mode'"):
        load_config(proj)

    (proj / "plyunit-build.json").write_text('{"jobs": true}', encoding="utf-8")
    with pytest.raises(ConfigError, match="not bool"):
        load_config(proj)


def test_init_config_and_schema(tmp_path: Path) -> None:
    proj = _setup_project(tmp_path, "main.py", "data")
    result = CliRunner().invoke(cli_main, ["init", str(proj)])
    assert result.exit_code == 0
    cfg_path = proj / "plyunit-build.json"
    schema_path = proj / "plyunit-build.schema.json"
    assert cfg_path.is_file()
    assert schema_path.is_file()

    # $schema is allowed and load_config succeeds on the generated file.
    cfg = load_config(proj)
    assert cfg.entry == "main.py"
    assert cfg.mode == "standalone"

    schema = generate_schema()
    assert schema["additionalProperties"] is False
    assert schema["properties"]["mode"]["enum"] == sorted(VALID_MODES)

    # Refuses to overwrite without force=True.
    with pytest.raises(ConfigError, match="already exists"):
        init_config(proj)
    assert init_config(proj, force=True, with_schema=False)[1] is None


def test_features_and_exclude_defaults_validation(tmp_path: Path) -> None:
    proj = _setup_project(tmp_path, "main.py", "data")
    # Old config without new fields stays valid and uses defaults.
    (proj / "plyunit-build.json").write_text('{"mode": "standalone"}', encoding="utf-8")
    cfg = load_config(proj)
    assert cfg.features == []
    assert cfg.exclude_defaults is True

    # Valid features + exclude_defaults=False.
    (proj / "plyunit-build.json").write_text(
        json.dumps({"features": ["imgui"], "exclude_defaults": False}),
        encoding="utf-8",
    )
    cfg = load_config(proj)
    assert cfg.features == ["imgui"]
    assert cfg.exclude_defaults is False

    # Invalid feature fails fast.
    (proj / "plyunit-build.json").write_text(
        json.dumps({"features": ["nonexistent"]}),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="Invalid feature"):
        load_config(proj)

    # Schema exposes enum for features and boolean default for exclude_defaults.
    schema = generate_schema()
    props = schema["properties"]
    assert isinstance(props, dict)
    assert props["features"]["items"]["enum"] == ["imgui"]
    assert props["exclude_defaults"] == {"type": "boolean", "default": True}


def test_validate_config_rejects_traversal_and_dot_pak_name(tmp_path: Path) -> None:
    from plyunit_build.config import BuildConfig, validate_config

    proj = _setup_project(tmp_path, "main.py", "data")
    outside_dir = tmp_path / "outside_assets"
    outside_dir.mkdir()
    outside_icon = tmp_path / "outside.ico"
    outside_icon.write_bytes(b"ICO")

    for bad_name in (".", ".."):
        with pytest.raises(ConfigError, match="pak_name"):
            validate_config(BuildConfig(pak_name=bad_name), proj)

    with pytest.raises(ConfigError, match="escapes project directory"):
        validate_config(BuildConfig(assets_dir="../outside_assets"), proj)

    with pytest.raises(ConfigError, match="escapes project directory"):
        validate_config(BuildConfig(icon="../outside.ico"), proj)


def test_assets_mode_validation_and_schema(tmp_path: Path) -> None:
    from plyunit_build.config import BuildConfig, validate_config

    proj = _setup_project(tmp_path, "main.py", "data")
    assert BuildConfig().assets_mode == "pak"

    # Folder mode allows empty pak_name.
    validate_config(BuildConfig(assets_mode="folder", pak_name=""), proj)

    # Pak mode rejects empty pak_name.
    with pytest.raises(ConfigError, match="pak_name"):
        validate_config(BuildConfig(assets_mode="pak", pak_name=""), proj)

    # Invalid assets_mode fails fast on load_config.
    (proj / "plyunit-build.json").write_text(
        '{"assets_mode": "zip"}', encoding="utf-8"
    )
    with pytest.raises(ConfigError, match="Invalid 'assets_mode'"):
        load_config(proj)

    # Schema exposes assets_mode enum with default "pak".
    schema = generate_schema()
    props = schema["properties"]
    assert isinstance(props, dict)
    assert props["assets_mode"] == {
        "type": "string",
        "default": "pak",
        "enum": ["folder", "pak"],
    }


def test_resolve_pak_key_preserves_spaces_and_tabs(tmp_path: Path) -> None:
    from plyunit_build.config import resolve_pak_key

    key_file = tmp_path / "secret.key"
    key_file.write_bytes(b"  my key\t\r\n")
    assert resolve_pak_key(key_file) == b"  my key\t"
