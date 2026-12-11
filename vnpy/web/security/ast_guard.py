"""
AST based safety validator for user supplied strategy source code.

The web service allows users to write and run python strategies on the
server, which turns the source editor into a remote code execution
surface. This module validates the source code against an allow list
before it is persisted or executed.

The rules are intentionally strict and cover three categories:

* imports: only a small set of numeric and data processing packages
  may be imported;
* calls: dynamic evaluation and file access primitives are rejected;
* attributes: dunder attributes are rejected, since they are the usual
  escape hatch for reaching the interpreter internals.
"""

import ast
from dataclasses import dataclass


# Packages that a strategy may import
ALLOWED_IMPORTS: frozenset[str] = frozenset({
    "abc",
    "bisect",
    "collections",
    "copy",
    "csv",
    "dataclasses",
    "datetime",
    "decimal",
    "enum",
    "fractions",
    "functools",
    "heapq",
    "itertools",
    "json",
    "math",
    "numpy",
    "pandas",
    "polars",
    "random",
    "re",
    "scipy",
    "sklearn",
    "statistics",
    "string",
    "talib",
    "torch",
    "typing",
    "vnpy",
})

# Root modules that must never be imported
FORBIDDEN_IMPORTS: frozenset[str] = frozenset({
    "asyncio",
    "builtins",
    "ctypes",
    "gc",
    "http",
    "importlib",
    "inspect",
    "marshal",
    "multiprocessing",
    "os",
    "pathlib",
    "pickle",
    "requests",
    "shutil",
    "signal",
    "socket",
    "ssl",
    "subprocess",
    "sys",
    "threading",
    "urllib",
    "webbrowser",
})

# Builtin functions that must never be called
FORBIDDEN_CALLS: frozenset[str] = frozenset({
    "__import__",
    "breakpoint",
    "compile",
    "eval",
    "exec",
    "exit",
    "globals",
    "input",
    "locals",
    "memoryview",
    "open",
    "quit",
    "vars",
})

# Attribute names that must never be accessed
FORBIDDEN_ATTRIBUTES: frozenset[str] = frozenset({
    "__builtins__",
    "__class__",
    "__code__",
    "__dict__",
    "__getattribute__",
    "__globals__",
    "__loader__",
    "__mro__",
    "__reduce__",
    "__subclasses__",
})


RULE_FORBIDDEN_IMPORT: str = "forbidden_import"
RULE_FORBIDDEN_CALL: str = "forbidden_call"
RULE_FORBIDDEN_ATTRIBUTE: str = "forbidden_attr"
RULE_NOT_STRATEGY: str = "not_alpha_strategy"
RULE_SYNTAX_ERROR: str = "syntax_error"


@dataclass(frozen=True)
class Violation:
    """
    A single rule violation found in the source code.
    """

    line: int
    column: int
    rule: str
    message: str


class SafetyError(Exception):
    """
    Raised when the source code violates the safety rules.
    """

    def __init__(self, violations: list[Violation]) -> None:
        """
        Constructor.
        """
        self.violations: list[Violation] = violations
        super().__init__(self.build_message())

    def build_message(self) -> str:
        """
        Build a Chinese message describing all violations.
        """
        if not self.violations:
            return "策略源码不安全"

        details: list[str] = [
            f"第{violation.line}行{violation.message}（{violation.rule}）"
            for violation in self.violations
        ]
        return "策略源码不安全：" + "；".join(details)


class _SafetyVisitor(ast.NodeVisitor):
    """
    Collect the violations of a parsed module.
    """

    def __init__(self) -> None:
        """
        Constructor.
        """
        self.violations: list[Violation] = []
        self.has_alpha_strategy: bool = False

    def add(self, node: ast.AST, rule: str, message: str) -> None:
        """
        Record a violation of the given node.
        """
        self.violations.append(
            Violation(
                line=getattr(node, "lineno", 0),
                column=getattr(node, "col_offset", 0),
                rule=rule,
                message=message
            )
        )

    def visit_Import(self, node: ast.Import) -> None:
        """
        Check the imported module names.
        """
        for alias in node.names:
            root: str = alias.name.split(".")[0]

            if root in FORBIDDEN_IMPORTS:
                self.add(node, RULE_FORBIDDEN_IMPORT, f"禁止导入模块 {root}")
            elif root not in ALLOWED_IMPORTS:
                self.add(node, RULE_FORBIDDEN_IMPORT, f"模块 {root} 不在允许列表中")

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        """
        Check the imported module names.
        """
        if node.level:
            self.add(node, RULE_FORBIDDEN_IMPORT, "禁止使用相对导入")
            return

        root: str = (node.module or "").split(".")[0]

        if not root:
            return

        if root in FORBIDDEN_IMPORTS:
            self.add(node, RULE_FORBIDDEN_IMPORT, f"禁止导入模块 {root}")
        elif root not in ALLOWED_IMPORTS:
            self.add(node, RULE_FORBIDDEN_IMPORT, f"模块 {root} 不在允许列表中")

    def visit_Call(self, node: ast.Call) -> None:
        """
        Check the called function name.
        """
        func: ast.expr = node.func

        if isinstance(func, ast.Name) and func.id in FORBIDDEN_CALLS:
            self.add(node, RULE_FORBIDDEN_CALL, f"禁止调用 {func.id}")

        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        """
        Check the accessed attribute name.
        """
        if node.attr in FORBIDDEN_ATTRIBUTES:
            self.add(node, RULE_FORBIDDEN_ATTRIBUTE, f"禁止访问属性 {node.attr}")
        elif node.attr.startswith("__") and node.attr.endswith("__"):
            self.add(node, RULE_FORBIDDEN_ATTRIBUTE, f"禁止访问属性 {node.attr}")

        self.generic_visit(node)

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        """
        Detect the AlphaStrategy subclasses.
        """
        for base in node.bases:
            if self.is_alpha_strategy_base(base):
                self.has_alpha_strategy = True

        self.generic_visit(node)

    def is_alpha_strategy_base(self, base: ast.expr) -> bool:
        """
        Check whether a base class refers to AlphaStrategy.
        """
        if isinstance(base, ast.Name):
            return base.id == "AlphaStrategy"

        if isinstance(base, ast.Attribute):
            return base.attr == "AlphaStrategy"

        return False


def check_strategy_source(source: str, filename: str = "strategy.py") -> list[Violation]:
    """
    Validate the source code and return the list of violations.

    An empty list means the source code is safe to run.
    """
    try:
        tree: ast.Module = ast.parse(source, filename=filename)
    except SyntaxError as e:
        return [
            Violation(
                line=e.lineno or 0,
                column=e.offset or 0,
                rule=RULE_SYNTAX_ERROR,
                message=f"语法错误：{e.msg}"
            )
        ]

    visitor: _SafetyVisitor = _SafetyVisitor()
    visitor.visit(tree)

    violations: list[Violation] = visitor.violations

    if not visitor.has_alpha_strategy:
        violations.append(
            Violation(
                line=0,
                column=0,
                rule=RULE_NOT_STRATEGY,
                message="源码中未找到继承 AlphaStrategy 的策略类"
            )
        )

    return violations


def assert_safe(source: str, filename: str = "strategy.py") -> None:
    """
    Validate the source code and raise SafetyError when it is not safe.
    """
    violations: list[Violation] = check_strategy_source(source, filename)

    if violations:
        raise SafetyError(violations)
