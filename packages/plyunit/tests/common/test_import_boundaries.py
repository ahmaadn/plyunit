"""Architectural guards for optional physics/ImGui boundaries."""

from __future__ import annotations

import ast
from importlib.util import resolve_name
from pathlib import Path

PKG = Path(__file__).resolve().parents[2] / "src" / "plyunit"
NEUTRAL_CORE_ROOTS = ("core", "events", "rendering", "tilemap", "utils")
OPTIONAL_VENDORS = ("pymunk", "imgui", "imgui_bundle", "OpenGL")


def _imports(path: Path) -> list[str]:
    """Resolve absolute, relative, and literal dynamic imports in a module."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    relative = path.relative_to(PKG.parent).with_suffix("")
    parts = relative.parts
    package = ".".join(parts[:-1])
    result: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            result.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                module = resolve_name("." * node.level + module, package)
            result.append(module)
            result.extend(module + "." + alias.name for alias in node.names)
        elif isinstance(node, ast.Call) and node.args:
            func = node.func
            name = (
                func.id
                if isinstance(func, ast.Name)
                else func.attr
                if isinstance(func, ast.Attribute)
                else ""
            )
            if name in {"import_module", "__import__"}:
                arg = node.args[0]
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    result.append(arg.value)
    return result


def _is_forbidden_for_ports(module: str) -> bool:
    """Ports only define physics contracts and must stay backend/UI-free."""
    top = module.split(".")[0]
    if top in (*OPTIONAL_VENDORS, "raylib", "pyray"):
        return True
    if module.startswith("plyunit.backends."):
        return not module.startswith("plyunit.backends.ports")
    return False


def _is_forbidden_for_core(module: str) -> bool:
    """Core modules must never pull optional physics/ImGui vendors directly."""
    top = module.split(".")[0]
    if top in OPTIONAL_VENDORS:
        return True
    if module.startswith("plyunit.backends.physics"):
        return True
    if module.startswith("plyunit.services.imgui"):
        return True
    return False


def test_ports_do_not_import_concrete_backends() -> None:
    offenders = [
        f"{path.relative_to(PKG)}: {module}"
        for path in (PKG / "backends" / "ports").rglob("*.py")
        for module in _imports(path)
        if _is_forbidden_for_ports(module)
    ]
    assert not offenders, "Concrete backend imports in ports:\n" + "\n".join(offenders)


def test_core_modules_do_not_import_optional_backends() -> None:
    offenders = [
        f"{path.relative_to(PKG)}: {module}"
        for root in NEUTRAL_CORE_ROOTS
        for path in (PKG / root).rglob("*.py")
        for module in _imports(path)
        if _is_forbidden_for_core(module)
    ]
    assert not offenders, (
        "Optional backend imports in core modules:\n" + "\n".join(offenders)
    )


def test_non_optional_services_do_not_import_optional_backends() -> None:
    offenders = [
        f"{path.relative_to(PKG)}: {module}"
        for path in (PKG / "services").rglob("*.py")
        if "imgui" not in path.relative_to(PKG / "services").parts
        for module in _imports(path)
        if (
            module.split(".")[0] in OPTIONAL_VENDORS
            or module.startswith("plyunit.backends.physics.pymunk")
        )
    ]
    assert not offenders, (
        "Optional vendor imports in non-optional services:\n" + "\n".join(offenders)
    )


def test_no_pyray_imports_in_src() -> None:
    offenders = [
        f"{path.relative_to(PKG)}: {module}"
        for path in PKG.rglob("*.py")
        for module in _imports(path)
        if module == "pyray" or module.startswith("pyray.")
    ]
    assert not offenders, "Forbidden pyray imports in src:\n" + "\n".join(offenders)
