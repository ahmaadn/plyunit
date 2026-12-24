"""Domain-specific exceptions for plyunit-vfs."""


class VFSError(Exception):
    """Base error for VFS operations."""


class AssetNotFoundError(VFSError, FileNotFoundError):
    """Raised when an asset path does not exist in the mounted VFS."""


class PathTraversalError(VFSError, ValueError):
    """Raised when a path escapes the VFS root or uses forbidden segments."""


class PakFormatError(VFSError):
    """Raised when a .pak archive header, flags, or TOC layout is invalid."""


class PakIntegrityError(VFSError):
    """Raised when CRC32, TOC digest, AEAD tag, or size check fails."""
