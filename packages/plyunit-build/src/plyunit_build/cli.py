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
from plyunit_build.meta import audit_assets_dir, prune_meta_dir, sync_meta_dir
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
            f"({pack_result.blob_count} blobs, {pack_result.deduped_entries} deduped, "
            f"{pack_result.raw_bytes} -> {pack_result.stored_bytes} bytes): "
            f"{pack_result.output_path}"
        )
        if pack_result.duplicate_groups:
            click.echo(
                f"Warning: {len(pack_result.duplicate_groups)} duplicate-content "
                "group(s) automatically deduplicated in .pak."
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
        f"({res.blob_count} blobs, {res.deduped_entries} deduped, "
        f"{res.raw_bytes} -> {res.stored_bytes} bytes): {res.output_path}"
    )
    if res.duplicate_groups:
        click.echo(
            f"Warning: {len(res.duplicate_groups)} duplicate-content group(s) "
            "automatically deduplicated in .pak."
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
            f"{item['path']}  blob={item['blob_id']}  raw={item['raw_size']}  "
            f"stored={item['stored_size']}  codec={item['codec']}  "
            f"crc={item['crc32']}  sha256={item['content_hash']}"
        )
    click.echo(f"Total entries: {len(entries)}")


@main.group("meta", help="Manage and audit centralized .meta.json registries.")
def cmd_meta() -> None:
    pass


def _resolve_assets_dir(project: Path) -> Path:
    project_dir = project.resolve()
    cfg_path = project_dir / "plyunit-build.json"
    if cfg_path.is_file():
        cfg = load_config(project_dir)
        return (project_dir / cfg.assets_dir).resolve()
    return project_dir


@cmd_meta.command("sync", help="Create or update .meta.json for an assets directory.")
@click.argument(
    "project",
    default=".",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
)
def cmd_meta_sync(project: Path) -> None:
    try:
        assets_dir = _resolve_assets_dir(project)
        entries, wrote, added, relinked = sync_meta_dir(assets_dir)
    except (BuildError, VFSError, FileNotFoundError) as exc:
        raise click.ClickException(str(exc)) from exc
    state = "updated" if wrote else "unchanged"
    click.echo(
        f".meta.json {state}: {len(entries)} entries "
        f"(+{added} added, {relinked} relinked) in {assets_dir}"
    )


@cmd_meta.command("prune", help="Remove missing entries from .meta.json.")
@click.argument(
    "project",
    default=".",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
)
def cmd_meta_prune(project: Path) -> None:
    try:
        assets_dir = _resolve_assets_dir(project)
        removed = prune_meta_dir(assets_dir)
    except (BuildError, VFSError, FileNotFoundError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Pruned {len(removed)} missing entries from .meta.json")


@cmd_meta.command("audit", help="Audit .meta.json, duplicates, and dangling refs.")
@click.argument(
    "project",
    default=".",
    type=click.Path(exists=True, file_okay=False, path_type=Path),
)
def cmd_meta_audit(project: Path) -> None:
    try:
        assets_dir = _resolve_assets_dir(project)
        report = audit_assets_dir(assets_dir)
    except (BuildError, VFSError, FileNotFoundError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Files scanned: {report.entry_count}")
    if report.duplicate_hash_groups:
        click.echo(f"Duplicate content groups: {len(report.duplicate_hash_groups)}")
        for group in report.duplicate_hash_groups:
            click.echo(f"  - {', '.join(group)}")
    if report.untracked_paths:
        click.echo(f"Untracked files: {', '.join(report.untracked_paths)}")
    if report.missing_paths:
        click.echo(f"Missing tracked files: {', '.join(report.missing_paths)}")
    if report.dangling_refs:
        click.echo("Dangling references:")
        for ref in report.dangling_refs:
            click.echo(f"  - {ref}")
    if report.errors:
        click.echo("Errors:")
        for err in report.errors:
            click.echo(f"  - {err}")
    if report.errors or report.missing_paths or report.dangling_refs:
        raise click.ClickException("Asset audit failed.")


if __name__ == "__main__":
    main()
