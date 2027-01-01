UV := uv run --no-sync
FILE ?=
FILES ?= .

.PHONY: help run build build-dry test test-file lint lint-fix format format-check typecheck arch check clean

help:
	@echo "Available targets:"
	@echo "  run           Launch ply-editor"
	@echo "  build         Build standalone executable with plyunit-build"
	@echo "  build-dry     Pack assets and preview Nuitka command (no compile)"
	@echo "  test          Run ply-editor pytest suite"
	@echo "  test-file     Run single test file (FILE=path)"
	@echo "  lint          Run ruff check"
	@echo "  lint-fix      Run ruff check --fix"
	@echo "  format        Run ruff format (FILES=path, default .)"
	@echo "  format-check  Run ruff format --check (FILES=path, default .)"
	@echo "  typecheck     Run pyrefly check"
	@echo "  arch          Run import-linter architecture check"
	@echo "  check         Run lint, typecheck, arch, and test"
	@echo "  clean         Remove local cache artifacts"

run:
	$(UV) python main.py

build:
	$(UV) plyunit-build build .

build-dry:
	$(UV) plyunit-build build . --dry-run

test:
	cd ../.. && $(UV) pytest projects/ply-editor/tests --no-cov

test-file:
	@test -n "$(FILE)" || (echo "Usage: make test-file FILE=tests/path.py" && exit 1)
	cd ../.. && $(UV) pytest "projects/ply-editor/$(FILE)" --no-cov

lint:
	$(UV) ruff check .

lint-fix:
	$(UV) ruff check --fix .

format:
	$(UV) ruff format $(FILES)

format-check:
	$(UV) ruff format --check $(FILES)

typecheck:
	$(UV) pyrefly check .

arch:
	PYTHONPATH=. $(UV) lint-imports --no-cache .importlinter

check: lint typecheck arch test

clean:
	rm -rf .pytest_cache .ruff_cache .import_linter_cache logs
