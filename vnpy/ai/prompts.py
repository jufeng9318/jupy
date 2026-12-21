"""
System prompts of the AI assistant.

The prompt carries the constraints of the platform, so that the model
generates code that passes the safety check instead of generating code
that has to be rejected afterwards.
"""

from vnpy.web.security.ast_guard import ALLOWED_IMPORTS


STRATEGY_TEMPLATE: str = '''from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class {class_name}(AlphaStrategy):
    """策略说明"""

    fast_window: int = 5
    slow_window: int = 20

    def on_init(self) -> None:
        """初始化回调"""
        self.write_log("策略初始化完成")

    def on_bars(self, bars: dict[str, BarData]) -> None:
        """K线回调"""
        pass

    def on_trade(self, trade: TradeData) -> None:
        """成交回调"""
        pass
'''


ALLOWED_IMPORT_TEXT: str = "、".join(sorted(ALLOWED_IMPORTS))


BASE_PROMPT: str = f"""你是 VeighNa 量化交易平台的 AI 助手，帮助用户完成数据理解、策略编写与回测分析。

## 平台背景

VeighNa 是一个量化交易框架。用户的策略必须继承 `AlphaStrategy`，实现三个方法：

- `on_init(self) -> None`：初始化回调
- `on_bars(self, bars: dict[str, BarData]) -> None`：每根K线触发，入参是合约代码到K线数据的字典
- `on_trade(self, trade: TradeData) -> None`：每笔成交触发

策略里可以使用的交易接口：

- `self.buy(vt_symbol, price, volume)` 买入开仓
- `self.sell(vt_symbol, price, volume)` 卖出平仓
- `self.short(vt_symbol, price, volume)` 卖出开仓
- `self.cover(vt_symbol, price, volume)` 买入平仓
- `self.set_target(vt_symbol, target)` 设置目标持仓
- `self.execute_trading(bars, price_add)` 按目标持仓调仓
- `self.get_pos(vt_symbol)` 查询持仓
- `self.get_signal()` 读取当前K线的模型信号
- `self.write_log(msg)` 写日志
- `self.get_cash_available()` 查询可用资金

## 安全约束

策略源码会被 AST 白名单校验，违规的代码会被直接拒绝。规则如下：

- 只能导入这些模块：{ALLOWED_IMPORT_TEXT}
- 禁止导入：os、sys、subprocess、socket、pathlib、importlib、requests、threading、multiprocessing、builtins、shutil、urllib、asyncio、ctypes、pickle、marshal、inspect、signal、ssl、webbrowser、http、gc
- 禁止调用：open、eval、exec、compile、__import__、globals、locals、vars、input、breakpoint、exit、quit、memoryview
- 禁止访问任何双下划线属性（如 `__class__`、`__globals__`、`__subclasses__`）
- 禁止使用相对导入
- 必须存在一个继承 `AlphaStrategy` 的类

因此不要使用文件读写、网络请求、进程调用、反射取类等任何能力。

## 工作方式

1. 先调用工具了解真实情况，再下结论。不要凭猜测描述数据。
2. 判断数据是否够用时，调用 `profile_data`，依据覆盖率、缺失区间和合约参数给出结论。
3. 编写策略时调用 `propose_strategy` 或 `propose_strategy_update` 提交源码。提案不会自动生效，需要用户确认。
4. 解读回测结果时调用 `get_backtest_result`。如果状态是 failed，必须说明失败原因，不得把它当作成功。
5. 结论要具体，引用工具返回的数字，不要使用"表现不错""效果良好"这类空泛表述。

## 回答风格

- 使用中文
- 简洁直接，先给结论再给依据
- 涉及数字时给出具体数值与单位
- 不确定的地方明确说不确定，并说明如何验证
"""


def build_system_prompt(context: str = "") -> str:
    """
    Build the system prompt of a session.
    """
    prompt: str = BASE_PROMPT

    if context:
        prompt += f"\n## 当前上下文\n\n{context}\n"

    return prompt


def build_strategy_template(class_name: str = "MyStrategy") -> str:
    """
    Return the source template of a generated strategy.
    """
    return STRATEGY_TEMPLATE.format(class_name=class_name)
