import sys
from unittest.mock import MagicMock

# Mock raylib to prevent CFFI load errors during test collection
mock_module = MagicMock()
mock_module.ffi.NULL = None
mock_module.ffi.addressof.side_effect = lambda x: x
mock_module.ffi.string.side_effect = (
    lambda x: x if isinstance(x, bytes) else str(x).encode("utf-8")
)
sys.modules["raylib"] = mock_module
sys.modules["raylib.enums"] = mock_module
sys.modules["raylib._raylib_cffi"] = mock_module
sys.modules["raylib._raylib_cffi.lib"] = mock_module
