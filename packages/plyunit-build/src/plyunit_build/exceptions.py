"""Exceptions for plyunit-build."""


class BuildError(Exception):
    """Raised when packing or Nuitka compilation fails."""


class ConfigError(BuildError, ValueError):
    """Raised when plyunit-build.json fails validation."""
