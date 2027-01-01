"""Click CLI for plyunit-build."""

from __future__ import annotations

from pathlib import Path

import click
from plyunit_vfs.exceptions import VFSError

from plyunit_build.config import (
    VALID_COMPILERS,
    VALID_COMPRESSIONS,
    VALID_ENCRYPTIONS,
    VALID_MODES,
    init_config,
    load_config,
    resolve_pak_key,
    validate_config,
)
from plyunit_build.exceptions import BuildError
from plyunit_build.nuitka import run_build
from plyunit_build.packer import inspect_pak, pack_directory


@click.group(help="PAK packer and Nuitka builder for plyunit.")
def main() -> None:
    pass


@main.command("init", help="Generate default plyunit-build.json (and JSON Schema).")
@click.argument("project", default=".", type=click.Path(path_type=Path))
@click.option("--force", is_flag=True, help="Overwrite existing plyunit-build.json.")
@click.option("--no-schema", is_flag=True, help="Skip generating JSON Schema file.")
def cmd_init(project: Path, force: bool, no_schema: bool) -> None:
    try:
        config_path, schema_path = init_config(
            project.resolve(), force=force, with_schema=not no_schema
        )
    except BuildError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Created {config_path}")
    if schema_path is not None:
        click.echo(f"Created {schema_path}")


@main.command("build", help="Pack assets and build with Nuitka.")
@click.argument(
    "project", type=click.Path(exists=True, file_okay=False, path_type=Path)
)
@click.option(
    "--config",
    type=click.Path(path_type=Path),
    default=None,
    help="Path to plyunit-build.json.",
)
@click.option("--mode", type=click.Choice(sorted(VALID_MODES)), default=None)
@click.option("--compiler", type=click.Choice(sorted(VALID_COMPILERS)), default=None)
@click.option(
    "--compression", type=click.Choice(sorted(VALID_COMPRESSIONS)), default=None
)
@click.option(
    "--encryption", type=click.Choice(sorted(VALID_ENCRYPTIONS)), default=None
)
@click.option(
    "--key-file",
    type=click.Path(path_type=Path),
    default=None,
    help="Path to encryption/XOR key file.",
)
@click.option("--no-console", is_flag=True)
@click.option("--dry-run", is_flag=True)
def cmd_build(
    project: Path,
    config: Path | None,
    mode: str | None,
    compiler: str | None,
    compression: str | None,
    encryption: str | None,
    key_file: Path | None,
    no_console: bool,
    dry_run: bool,
) -> None:
    try:
        project_dir = project.resolve()
        cfg = load_config(project_dir, config_path=config.resolve() if config else None)
        if mode is not None:
            cfg.mode = mode  # type: ignore[assignment]
        if compiler is not None:
            cfg.compiler = compiler  # type: ignore[assignment]
        if compression is not None:
            cfg.compression = compression  # type: ignore[assignment]
        if encryption is not None:
            cfg.encryption = encryption  # type: ignore[assignment]
        if no_console:
            cfg.console = False
        validate_config(cfg, project_dir)
        key = resolve_pak_key(key_file)
        pack_result, cmd = run_build(project_dir, cfg, key=key, dry_run=dry_run)
    except (BuildError, VFSError, FileNotFoundError, RuntimeError) as exc:
        raise click.ClickException(str(exc)) from exc
    if pack_result is None:
        click.echo("Skipping .pak packaging (assets_mode=folder)")
    else:
        click.echo(
            f"Packed {pack_result.entry_count} entries "
            f"({pack_result.raw_bytes} -> {pack_result.stored_bytes} bytes): "
            f"{pack_result.output_path}"
        )
    if dry_run:
        click.echo("Nuitka command (dry-run):")
        click.echo("  " + " ".join(cmd))


@main.command("pack", help="Pack an assets directory into a .pak archive.")
@click.argument("source", type=click.Path(exists=True, file_okay=False, path_type=Path))
@click.option(
    "-o",
    "--output",
    required=True,
    type=click.Path(path_type=Path),
    help="Output .pak path.",
)
@click.option(
    "--compression", type=click.Choice(sorted(VALID_COMPRESSIONS)), default="zlib"
)
@click.option(
    "--encryption", type=click.Choice(sorted(VALID_ENCRYPTIONS)), default="none"
)
@click.option(
    "--key-file",
    type=click.Path(path_type=Path),
    default=None,
    help="Path to encryption/XOR key file.",
)
@click.option("--exclude", multiple=True, help="Glob pattern to exclude.")
def cmd_pack(
    source: Path,
    output: Path,
    compression: str,
    encryption: str,
    key_file: Path | None,
    exclude: tuple[str, ...],
) -> None:
    try:
        key = resolve_pak_key(key_file)
        res = pack_directory(
            source,
            output,
            compression=compression,
            encryption=encryption,
            key=key,
            exclude=exclude,
        )
    except (BuildError, VFSError, FileNotFoundError, RuntimeError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(
        f"Packed {res.entry_count} entries "
        f"({res.raw_bytes} -> {res.stored_bytes} bytes): {res.output_path}"
    )


@main.command("inspect", help="List and optionally verify a .pak archive.")
@click.argument("pak", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option(
    "--key-file",
    type=click.Path(path_type=Path),
    default=None,
    help="Path to encryption/XOR key file.",
)
@click.option("--verify", is_flag=True)
def cmd_inspect(pak: Path, key_file: Path | None, verify: bool) -> None:
    try:
        key = resolve_pak_key(key_file)
        entries = inspect_pak(pak, key=key, verify=verify)
    except (BuildError, VFSError, FileNotFoundError, RuntimeError) as exc:
        raise click.ClickException(str(exc)) from exc
    for item in entries:
        click.echo(
            f"{item['path']}  raw={item['raw_size']}  "
            f"stored={item['stored_size']}  codec={item['codec']}  crc={item['crc32']}"
        )
    click.echo(f"Total entries: {len(entries)}")


if __name__ == "__main__":
    main()
