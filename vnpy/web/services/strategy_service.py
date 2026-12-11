"""
Strategy management exposed to the web frontend.

This module is the only place where user supplied source code enters the
system. The source code is always validated by the AST guard before it
is written to disk, so that the web frontend cannot be used to run
arbitrary code on the server.
"""

import ast
from typing import Any

from vnpy.strategy_manager.engine import StrategyError, StrategyManagerEngine

from ..security.ast_guard import SafetyError, assert_safe


STRATEGY_TEMPLATE: str = '''"""
Strategy template.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class {class_name}(AlphaStrategy):
    """Template alpha strategy"""

    def on_init(self) -> None:
        """Strategy initialization callback"""
        self.write_log("策略初始化完成")

    def on_trade(self, trade: TradeData) -> None:
        """Trade execution callback"""
        pass

    def on_bars(self, bars: dict[str, BarData]) -> None:
        """Bar slice callback"""
        pass
'''


def build_template(name: str) -> str:
    """
    Return the source template of a new strategy.
    """
    class_name: str = "".join(part.capitalize() for part in name.split("_")) + "Strategy"
    return STRATEGY_TEMPLATE.format(class_name=class_name)


def guess_class_name(source: str) -> str:
    """
    Guess the strategy class name from the source code.
    """
    try:
        tree: ast.Module = ast.parse(source)
    except SyntaxError:
        return ""

    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef):
            for base in node.bases:
                if isinstance(base, ast.Name) and base.id == "AlphaStrategy":
                    return node.name

    return ""


def list_strategies(engine: StrategyManagerEngine) -> list[dict[str, Any]]:
    """
    Return all the registered strategies.
    """
    engine.load_setting()

    strategies: list[dict[str, Any]] = []

    for name in engine.get_strategy_names():
        entry: dict = engine.get_strategy(name) or {}
        strategies.append({
            "name": name,
            "module_name": entry.get("module_name", ""),
            "class_name": entry.get("class_name", ""),
            "file_path": entry.get("file_path", ""),
            "setting": entry.get("setting", {}),
        })

    return strategies


def create_strategy(engine: StrategyManagerEngine, name: str, source: str) -> dict[str, Any]:
    """
    Create a new strategy and register it.
    """
    if not name:
        raise StrategyError("请输入策略名称")

    if name in engine.get_strategy_names():
        raise StrategyError(f"策略{name}已存在")

    if not source:
        source = build_template(name)

    assert_safe(source, f"{name}.py")

    path = engine.create_strategy_file(name, source)

    class_name: str = guess_class_name(source)
    if not class_name:
        class_name = "".join(part.capitalize() for part in name.split("_")) + "Strategy"

    entry: dict = engine.register_strategy(
        name=name,
        module_name=name,
        class_name=class_name,
        file_path=str(path)
    )

    return entry


def import_strategy(engine: StrategyManagerEngine, name: str, source: str) -> dict[str, Any]:
    """
    Import an existing strategy source and register it.
    """
    if name in engine.get_strategy_names():
        raise StrategyError(f"策略{name}已存在")

    assert_safe(source, f"{name}.py")

    path = engine.create_strategy_file(name, source)

    class_name: str = guess_class_name(source)
    if not class_name:
        raise StrategyError("无法识别策略类，请调整源码后重新导入")

    entry: dict = engine.register_strategy(
        name=name,
        module_name=name,
        class_name=class_name,
        file_path=str(path)
    )

    return entry


def write_source(engine: StrategyManagerEngine, name: str, source: str) -> None:
    """
    Write the source code of a strategy.
    """
    assert_safe(source, f"{name}.py")
    engine.write_source(name, source)


def check_source(engine: StrategyManagerEngine, name: str, source: str) -> dict[str, Any]:
    """
    Check the source code of a strategy without saving it.
    """
    assert_safe(source, f"{name}.py")
    engine.check_syntax(source, f"{name}.py")

    return {
        "ok": True,
        "class_name": guess_class_name(source),
    }


def reload_strategy(engine: StrategyManagerEngine, name: str) -> dict[str, Any]:
    """
    Reload the source code of a strategy and return its parameters.
    """
    cls = engine.reload_strategy(name)

    return {
        "class_name": cls.__name__,
        "parameters": engine.get_strategy_parameters(name),
    }


def delete_strategy(engine: StrategyManagerEngine, name: str) -> None:
    """
    Remove a strategy from the registry.
    """
    engine.unregister_strategy(name)


def get_parameters(engine: StrategyManagerEngine, name: str) -> dict[str, Any]:
    """
    Return the editable parameters of a strategy.
    """
    return engine.get_strategy_parameters(name)


def update_setting(engine: StrategyManagerEngine, name: str, setting: dict) -> None:
    """
    Update the default parameters of a strategy.
    """
    engine.validate_setting(name, setting)
    engine.update_strategy_setting(name, setting)


def validate_setting(engine: StrategyManagerEngine, name: str, setting: dict) -> None:
    """
    Validate the parameters against the strategy class.
    """
    engine.validate_setting(name, setting)


def read_source(engine: StrategyManagerEngine, name: str) -> str:
    """
    Return the source code of a strategy.
    """
    return engine.read_source(name)


def safety_error_detail(error: SafetyError) -> str:
    """
    Return the Chinese message of a safety error.
    """
    return error.build_message()
