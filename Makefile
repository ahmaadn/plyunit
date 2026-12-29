UV := uv run --no-sync
FILE ?=
FILES ?= .

.PHONY: help init sync rebuild-native verify hooks \
	test test-file lint lint-fix format format-check typecheck check \
	editor editor-test editor-lint editor-typecheck editor-arch editor-check \
	example docs docs-build bench-bunny clean

help:
	@echo "Available targets:"
	@echo "  init            Sync workspace, build native extension, configure hooks, verify"
	@echo "  sync            Run uv sync"
	@echo "  rebuild-native  Reinstall/rebuild plyunit-native C extension"
	@echo "  verify          Verify Python env, raylib, and native C extension"
	@echo "  hooks           Configure git core.hooksPath to .githooks"
	@echo "  test            Run full pytest suite"
	@echo "  test-file       Run single test file without cov gate (FILE=path)"
	@echo "  lint            Run ruff check"
	@echo "  lint-fix        Run ruff check --fix"
	@echo "  format          Run ruff format (FILES=path, default .)"
	@echo "  format-check    Run ruff format --check (FILES=path, default .)"
	@echo "  typecheck       Run pyrefly check"
	@echo "  check           Run lint, typecheck, and test"
	@echo "  editor          Launch ply-editor"
	@echo "  editor-test     Run ply-editor pytest suite"
	@echo "  editor-lint     Run ruff check on ply-editor"
	@echo "  editor-typecheck Run pyrefly check on ply-editor"
	@echo "  editor-arch     Run import-linter check on ply-editor"
	@echo "  editor-check    Run ply-editor lint, typecheck, arch, and test"
	@echo "  example         List available examples"
	@echo "  docs            Serve MkDocs documentation locally"
	@echo "  docs-build      Build MkDocs documentation"
	@echo "  bench-bunny     Run 8000-bunny 60 FPS regression benchmark"
	@echo "  clean           Remove build, cache, and coverage artifacts"

init: hooks sync
	$(UV) python scripts/verify_install.py

sync:
	uv sync

rebuild-native:
	uv sync --reinstall-package plyunit-native

verify:
	$(UV) python scripts/verify_install.py

hooks:
	git config core.hooksPath .githooks

test:
	$(UV) pytest

test-file:
	@test -n "$(FILE)" || (echo "Usage: make test-file FILE=path/to/test.py" && exit 1)
	$(UV) pytest "$(FILE)" --no-cov

lint:
	$(UV) ruff check .

lint-fix:
	$(UV) ruff check --fix .

format:
	$(UV) ruff format $(FILES)

format-check:
	$(UV) ruff format --check $(FILES)

typecheck:
	$(UV) pyrefly check

check: lint typecheck test

editor:
	$(UV) python projects/ply-editor/main.py

editor-test:
	$(UV) pytest projects/ply-editor/tests --no-cov

editor-lint:
	$(UV) ruff check projects/ply-editor

editor-typecheck:
	$(UV) pyrefly check projects/ply-editor

editor-arch:
	PYTHONPATH=projects/ply-editor $(UV) lint-imports --no-cache projects/ply-editor/.importlinter

editor-check: editor-lint editor-typecheck editor-arch editor-test

example:
	$(UV) python examples/cli.py --list

docs:
	uv run --no-sync --group docs mkdocs serve

docs-build:
	uv run --no-sync --group docs mkdocs build

bench-bunny:
	$(UV) python -m benchmarks.bunny_benchmark --bunnies 8000 --target-bunnies 8000 --target-fps 60 --fps-mode capped --duration-seconds 10

clean:
	rm -rf .pytest_cache .ruff_cache site .coverage
