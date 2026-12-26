"""Folder-exclude patterns: glob parsing, matching, and layered merging."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from scripts.core import limits

logger = logging.getLogger(__name__)


def normalize_pattern(raw: Any) -> str:
    """Clean up a single exclude pattern."""
    if not isinstance(raw, str):
        return ""
    text = raw.strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    text = text.strip("/")
    if text in ("", ".", ".."):
        return ""
    return text


def normalize_patterns(raw: Any) -> tuple[str, ...]:
    """Clean up a list of patterns, dropping duplicates, keeping order."""
    if isinstance(raw, str) or not isinstance(raw, (list, tuple, set, frozenset)):
        return ()
    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        pattern = normalize_pattern(item)
        if pattern and pattern not in seen:
            seen.add(pattern)
            out.append(pattern)
    return tuple(out)


def _translate(pattern: str) -> str:
    """Translate a glob pattern into a regex source."""
    out: list[str] = []
    i = 0
    length = len(pattern)
    while i < length:
        char = pattern[i]
        if char == "*":
            if pattern.startswith("**", i):
                i += 2
                if pattern.startswith("/", i):
                    i += 1
                    out.append("(?:.*/)?")
                else:
                    out.append(".*")
            else:
                i += 1
                out.append("[^/]*")
            continue
        if char == "?":
            i += 1
            out.append("[^/]")
            continue
        if char == "[":
            end = pattern.find("]", i + 1)
            if end == -1:
                i += 1
                out.append(re.escape("["))
                continue
            body = pattern[i + 1 : end]
            i = end + 1
            if body.startswith("!"):
                body = "^" + body[1:]
            out.append(f"[{body}]")
            continue
        i += 1
        out.append(re.escape(char))
    return "".join(out)


def _compile(pattern: str) -> re.Pattern[str] | None:
    """Compile one pattern to a regex, logging and skipping on error."""
    try:
        return re.compile(f"^{_translate(pattern)}$", re.IGNORECASE)
    except re.error:
        logger.warning("Invalid exclude pattern '%s', skipped", pattern)
        return None


@dataclass(frozen=True, slots=True)
class ExcludeRules:
    """A compiled set of exclude patterns."""

    patterns: tuple[str, ...] = ()
    _name_res: tuple[re.Pattern[str], ...] = field(
        default=(), repr=False, compare=False, hash=False
    )
    _path_res: tuple[re.Pattern[str], ...] = field(
        default=(), repr=False, compare=False, hash=False
    )

    @classmethod
    def build(cls, patterns: Any) -> ExcludeRules:
        """Compile a list of patterns into ready-to-use rules."""
        cleaned = normalize_patterns(patterns)
        names: list[re.Pattern[str]] = []
        paths: list[re.Pattern[str]] = []
        for pattern in cleaned:
            compiled = _compile(pattern)
            if compiled is None:
                continue
            if "/" in pattern:
                paths.append(compiled)
            else:
                names.append(compiled)
        return cls(
            patterns=cleaned,
            _name_res=tuple(names),
            _path_res=tuple(paths),
        )

    @property
    def is_empty(self) -> bool:
        return not self._name_res and not self._path_res

    def is_excluded_dir(self, name: str, relative_path: str) -> bool:
        if any(regex.match(name) for regex in self._name_res):
            return True
        candidate = normalize_pattern(relative_path)
        if not candidate:
            return False
        return any(regex.match(candidate) for regex in self._path_res)

    def is_excluded_relative(self, relative_path: str) -> bool:
        candidate = normalize_pattern(relative_path)
        if not candidate:
            return False
        parts = candidate.split("/")
        for i in range(len(parts)):
            if self.is_excluded_dir(parts[i], "/".join(parts[: i + 1])):
                return True
        return False

    def is_excluded_path(self, path: Path, root: Path) -> bool:
        try:
            relative = Path(path).relative_to(root).as_posix()
        except ValueError:
            return False
        return self.is_excluded_relative(relative)


def resolve_excludes(
    global_patterns: Any,
    project_patterns: Any = None,
    *,
    override: bool = True,
) -> ExcludeRules:
    """Merge the global and project lists into one rule set."""
    globals_ = normalize_patterns(global_patterns)
    project = normalize_patterns(project_patterns)

    if project and override:
        base: tuple[str, ...] = project
    else:
        base = (*globals_, *project)
    return ExcludeRules.build((*base, *limits.ALWAYS_EXCLUDED))
