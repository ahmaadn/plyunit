"""Flow-oriented tests for folder-exclude glob normalization and matching."""

from __future__ import annotations

from pathlib import Path

from scripts.core import limits
from scripts.core.exclude import (
    ExcludeRules,
    normalize_pattern,
    normalize_patterns,
    resolve_excludes,
)


def test_normalize_pattern_and_patterns() -> None:
    assert normalize_pattern(123) == ""
    assert normalize_pattern("") == ""
    assert normalize_pattern(".") == ""
    assert normalize_pattern("..") == ""
    assert normalize_pattern("  ././build\\out/  ") == "build/out"
    assert normalize_pattern("///cache///") == "cache"

    assert normalize_patterns("node_modules") == ()
    assert normalize_patterns(42) == ()
    assert normalize_patterns(
        ["./dist/", "dist", "build\\temp", "", "..", "assets/*.tmp"]
    ) == ("dist", "build/temp", "assets/*.tmp")


def test_exclude_rules_matching_globs_and_paths(tmp_path: Path) -> None:
    rules = ExcludeRules.build(
        [
            "__pycache__",
            "*.egg-info",
            "temp/?",
            "cache/[a-c]",
            "logs/[!0-9]",
            "unclosed[",
            "assets/**/raw",
            "build/**",
            "[]]",  # invalid regex -> safely skipped
        ]
    )
    assert rules.is_empty is False
    assert ExcludeRules.build([]).is_empty is True

    # Name-level matches (case-insensitive)
    assert rules.is_excluded_dir("__PYCACHE__", "src/__PYCACHE__") is True
    assert rules.is_excluded_dir("pkg.egg-info", "pkg.egg-info") is True
    assert rules.is_excluded_dir("src", "src") is False
    assert rules.is_excluded_dir("src", "") is False

    # Single-char, character-class, negated-class, unclosed bracket
    assert rules.is_excluded_relative("temp/a") is True
    assert rules.is_excluded_relative("temp/ab") is False
    assert rules.is_excluded_relative("cache/b") is True
    assert rules.is_excluded_relative("cache/z") is False
    assert rules.is_excluded_relative("logs/a") is True
    assert rules.is_excluded_relative("logs/5") is False
    assert rules.is_excluded_relative("unclosed[") is True

    # Double-star path matching
    assert rules.is_excluded_relative("assets/raw") is True
    assert rules.is_excluded_relative("assets/ui/icons/raw") is True
    assert rules.is_excluded_relative("assets/ui/icons/raw/file.png") is True
    assert rules.is_excluded_relative("build/out/app.exe") is True
    assert rules.is_excluded_relative("") is False

    # Path matching relative to root (and outside root)
    root = tmp_path / "project"
    assert rules.is_excluded_path(root / "src" / "__pycache__" / "x.pyc", root) is True
    assert rules.is_excluded_path(root / "src" / "main.py", root) is False
    assert rules.is_excluded_path(tmp_path / "outside" / "main.py", root) is False


def test_resolve_excludes_override_and_merge() -> None:
    overridden = resolve_excludes(["global_a"], ["proj_b"], override=True)
    assert "global_a" not in overridden.patterns
    assert "proj_b" in overridden.patterns
    for always in limits.ALWAYS_EXCLUDED:
        assert always in overridden.patterns

    merged = resolve_excludes(["global_a"], ["proj_b"], override=False)
    assert "global_a" in merged.patterns
    assert "proj_b" in merged.patterns
    for always in limits.ALWAYS_EXCLUDED:
        assert always in merged.patterns

    fallback_global = resolve_excludes(["global_a"], None, override=True)
    assert "global_a" in fallback_global.patterns
