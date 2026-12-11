"""
Tests of the AST based safety validator of the web service.
"""

import pytest

from vnpy.web.security.ast_guard import (
    RULE_FORBIDDEN_ATTRIBUTE,
    RULE_FORBIDDEN_CALL,
    RULE_FORBIDDEN_IMPORT,
    RULE_NOT_STRATEGY,
    SafetyError,
    assert_safe,
    check_strategy_source
)


SAFE_SOURCE: str = '''"""
Safe demo strategy.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData

import numpy as np
import pandas as pd


class DemoStrategy(AlphaStrategy):
    """Demo strategy"""

    top_k: int = 5

    def on_init(self) -> None:
        """Strategy initialization callback"""
        self.write_log("策略初始化完成")

    def on_trade(self, trade: TradeData) -> None:
        """Trade execution callback"""
        pass

    def on_bars(self, bars: dict[str, BarData]) -> None:
        """Bar slice callback"""
        values = np.mean([bar.close_price for bar in bars.values()])
        frame = pd.DataFrame([{"value": values}])
        self.write_log(str(frame.shape))
'''


def test_safe_source_passes() -> None:
    """
    A strategy using the allowed packages must be accepted.
    """
    violations = check_strategy_source(SAFE_SOURCE)

    assert violations == []


def test_forbidden_import_is_rejected() -> None:
    """
    Importing a dangerous module must be reported.
    """
    source: str = SAFE_SOURCE.replace(
        "import numpy as np",
        "import os\nimport numpy as np"
    )

    violations = check_strategy_source(source)

    assert violations
    assert violations[0].rule == RULE_FORBIDDEN_IMPORT
    assert "os" in violations[0].message


def test_forbidden_call_is_rejected() -> None:
    """
    Calling eval must be reported.
    """
    source: str = SAFE_SOURCE.replace(
        "self.write_log(\"策略初始化完成\")",
        "self.write_log(str(eval(\"1 + 1\")))"
    )

    violations = check_strategy_source(source)

    assert violations
    assert violations[0].rule == RULE_FORBIDDEN_CALL
    assert "eval" in violations[0].message


def test_forbidden_attribute_is_rejected() -> None:
    """
    Accessing a dunder attribute must be reported.
    """
    source: str = SAFE_SOURCE.replace(
        "self.write_log(\"策略初始化完成\")",
        "self.write_log(str(self.__class__.__name__))"
    )

    violations = check_strategy_source(source)

    assert violations
    assert violations[0].rule == RULE_FORBIDDEN_ATTRIBUTE


def test_open_is_rejected() -> None:
    """
    Calling open must be reported.
    """
    source: str = SAFE_SOURCE.replace(
        "self.write_log(\"策略初始化完成\")",
        "self.write_log(open(\"/etc/passwd\").read())"
    )

    violations = check_strategy_source(source)

    assert violations
    assert violations[0].rule == RULE_FORBIDDEN_CALL


def test_module_without_strategy_is_rejected() -> None:
    """
    A module without an AlphaStrategy subclass must be reported.
    """
    source: str = "def helper() -> None:\n    pass\n"

    violations = check_strategy_source(source)

    assert violations
    assert violations[0].rule == RULE_NOT_STRATEGY


def test_syntax_error_is_reported() -> None:
    """
    A syntax error must be reported instead of raising.
    """
    violations = check_strategy_source("class Broken(:\n    pass\n")

    assert violations
    assert violations[0].rule == "syntax_error"


def test_assert_safe_raises_with_chinese_message() -> None:
    """
    The safety error must carry a Chinese message with the line number.
    """
    source: str = "import os\n" + SAFE_SOURCE

    with pytest.raises(SafetyError) as exc_info:
        assert_safe(source)

    message: str = exc_info.value.build_message()

    assert "策略源码不安全" in message
    assert "第1行" in message
    assert "forbidden_import" in message


def test_assert_safe_accepts_valid_source() -> None:
    """
    A valid strategy must not raise.
    """
    assert_safe(SAFE_SOURCE)
