import importlib.util
import pathlib
import sys
from unittest.mock import MagicMock

# Load raylib.enums and raylib.defines directly without loading CFFI
_raylib_spec = importlib.util.find_spec("raylib")
assert _raylib_spec is not None and _raylib_spec.origin is not None


def _load_raylib_submodule(name: str, filename: str):
    path = pathlib.Path(_raylib_spec.origin).with_name(filename)  # type: ignore[arg-type]
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


enums_mod = _load_raylib_submodule("raylib.enums", "enums.py")
defines_mod = _load_raylib_submodule("raylib.defines", "defines.py")

# Mock raylib to prevent CFFI load errors during test collection
mock_module = MagicMock()
mock_module.ffi.NULL = None
mock_module.ffi.addressof.side_effect = lambda x: x
mock_module.ffi.string.side_effect = lambda x: (
    x if isinstance(x, bytes) else str(x).encode("utf-8")
)
mock_module.enums = enums_mod
mock_module.defines = defines_mod
for _enum_cls in (
    enums_mod.ConfigFlags,
    enums_mod.KeyboardKey,
    enums_mod.ShaderUniformDataType,
    enums_mod.TextureFilter,
    enums_mod.TextureWrap,
):
    for _member in _enum_cls:
        setattr(mock_module, _member.name, int(_member))

sys.modules["raylib"] = mock_module
sys.modules["raylib.enums"] = enums_mod
sys.modules["raylib.defines"] = defines_mod
sys.modules["raylib._raylib_cffi"] = mock_module
sys.modules["raylib._raylib_cffi.lib"] = mock_module
