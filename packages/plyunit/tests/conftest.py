import importlib.util
import pathlib
import sys
from unittest.mock import MagicMock

# Load raylib.enums directly without loading CFFI
_raylib_spec = importlib.util.find_spec("raylib")
assert _raylib_spec is not None and _raylib_spec.origin is not None
_enums_path = pathlib.Path(_raylib_spec.origin).with_name("enums.py")
_enums_spec = importlib.util.spec_from_file_location("raylib.enums", _enums_path)
assert _enums_spec is not None and _enums_spec.loader is not None
enums_mod = importlib.util.module_from_spec(_enums_spec)
_enums_spec.loader.exec_module(enums_mod)

# Mock raylib to prevent CFFI load errors during test collection
mock_module = MagicMock()
mock_module.ffi.NULL = None
mock_module.ffi.addressof.side_effect = lambda x: x
mock_module.ffi.string.side_effect = lambda x: (
    x if isinstance(x, bytes) else str(x).encode("utf-8")
)
mock_module.enums = enums_mod
for _enum_cls in (
    enums_mod.ConfigFlags,
    enums_mod.ShaderUniformDataType,
    enums_mod.TextureFilter,
    enums_mod.TextureWrap,
):
    for _member in _enum_cls:
        setattr(mock_module, _member.name, int(_member))

sys.modules["raylib"] = mock_module
sys.modules["raylib.enums"] = enums_mod
sys.modules["raylib._raylib_cffi"] = mock_module
sys.modules["raylib._raylib_cffi.lib"] = mock_module
