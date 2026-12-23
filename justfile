set windows-shell := ["pwsh.exe", "-NoLogo", "-Command"]

uv_run := "uv run --no-sync"

# List available recipes
default:
    @just --list

# Sync workspace, configure git hooks, and verify install
init: hooks sync verify

# Sync workspace dependencies
sync:
    uv sync

# Rebuild native C extension (plyunit-native)
rebuild-native:
    uv sync --reinstall-package plyunit-native

# Verify Python env, raylib, and native C extension
verify:
    {{uv_run}} python scripts/verify_install.py

# Configure git hooks path to .githooks
hooks:
    git config core.hooksPath .githooks

# Run full pytest suite
test *args:
    {{uv_run}} pytest {{args}}

# Run a single test file without the coverage gate
test-file file *args:
    {{uv_run}} pytest {{file}} --no-cov {{args}}

# Run ruff linter
lint:
    {{uv_run}} ruff check .

# Run ruff linter with auto-fix
lint-fix:
    {{uv_run}} ruff check --fix .

# Format files with ruff (pass paths, or '.' for all)
format *files=".":
    {{uv_run}} ruff format {{files}}

# Check formatting with ruff
format-check *files=".":
    {{uv_run}} ruff format --check {{files}}

# Run pyrefly typechecker
typecheck:
    {{uv_run}} pyrefly check

# Run lint, typecheck, and full test suite
check: lint typecheck test

# Launch ply-editor
editor:
    {{uv_run}} python projects/ply-editor/main.py

# Run ply-editor pytest suite
editor-test *args:
    {{uv_run}} pytest projects/ply-editor/tests --no-cov {{args}}

# Run ruff check on ply-editor
editor-lint:
    {{uv_run}} ruff check projects/ply-editor

# Run pyrefly check on ply-editor
editor-typecheck:
    {{uv_run}} pyrefly check projects/ply-editor

# Run import-linter architecture check on ply-editor
editor-arch:
    $env:PYTHONPATH = "projects/ply-editor"; {{uv_run}} lint-imports --no-cache projects/ply-editor/.importlinter

# Run ply-editor lint, typecheck, arch, and test suite
editor-check: editor-lint editor-typecheck editor-arch editor-test

# Run examples CLI (defaults to --list)
example *args="--list":
    {{uv_run}} python examples/cli.py {{args}}

# Serve MkDocs documentation locally
docs:
    uv run --no-sync --group docs mkdocs serve

# Build MkDocs documentation
docs-build:
    uv run --no-sync --group docs mkdocs build

# Run 8000-bunny 60 FPS regression benchmark
bench-bunny:
    {{uv_run}} python -m benchmarks.bunny_benchmark --bunnies 8000 --target-bunnies 8000 --target-fps 60 --fps-mode capped --duration-seconds 10
