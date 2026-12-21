"""
Verify that the web module does not depend on the Qt based user interface.

The web service has to run on a headless server without PySide6, so no
module below ``vnpy/web`` may import the desktop user interface.
"""

import ast
from pathlib import Path

import pytest


PACKAGE_ROOT: Path = Path(__file__).parent.parent.joinpath("vnpy")

# Both the web service and the AI assistant have to run on a headless
# server without PySide6
ROOTS: tuple[Path, ...] = (
    PACKAGE_ROOT.joinpath("web"),
    PACKAGE_ROOT.joinpath("ai"),
)

FORBIDDEN_MODULES: tuple[str, ...] = (
    "vnpy.trader.ui",
    "vnpy.chart",
    "vnpy.strategy_manager.ui",
)


def iter_python_files() -> list[Path]:
    """
    Return all the python files of the web and AI modules.
    """
    files: list[Path] = []

    for root in ROOTS:
        if root.exists():
            files.extend(root.rglob("*.py"))

    return sorted(files)


def test_web_module_has_files() -> None:
    """
    The web module must not be empty.
    """
    assert iter_python_files()


@pytest.mark.parametrize("path", iter_python_files(), ids=lambda p: p.name)
def test_no_qt_import(path: Path) -> None:
    """
    A web module must not import the desktop user interface.
    """
    tree: ast.Module = ast.parse(path.read_text(encoding="UTF-8"))

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name not in FORBIDDEN_MODULES, f"{path.name} 导入了 {alias.name}"

        if isinstance(node, ast.ImportFrom):
            module: str = node.module or ""

            for forbidden in FORBIDDEN_MODULES:
                assert not module.startswith(forbidden), f"{path.name} 导入了 {module}"


def test_web_module_does_not_import_pyside6() -> None:
    """
    A web module must not import PySide6 or pyqtgraph.
    """
    for path in iter_python_files():
        content: str = path.read_text(encoding="UTF-8")

        assert "PySide6" not in content, f"{path.name} 引用了 PySide6"
        assert "pyqtgraph" not in content, f"{path.name} 引用了 pyqtgraph"
