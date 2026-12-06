"""
End to end verification of the strategy manager parameter optimization.

Builds a synthetic lab, registers a strategy, runs a small brute-force
optimization and verifies that each result is persisted as a run record.

Run with:
    python examples/strategy_manager/run_optimization.py
"""

import shutil
import sys
from pathlib import Path
from datetime import datetime

sys.path.insert(0, str(Path(__file__).parent.parent.parent))

import polars as pl

from vnpy.trader.constant import Interval
from vnpy.trader.optimize import OptimizationSetting
from vnpy.alpha.lab import AlphaLab

from vnpy.strategy_manager.engine import StrategyManagerEngine
from vnpy.strategy_manager.recorder import BacktestRecorder


WORK_DIR: Path = Path(__file__).parent.joinpath("workspace")
LAB_PATH: Path = WORK_DIR.joinpath("lab")
SYMBOLS: list[str] = ["600000.SSE", "600001.SSE", "600002.SSE"]
DAYS: int = 60
START: datetime = datetime(2020, 1, 1)

STRATEGY_SOURCE: str = '''"""
Optimization demo strategy.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class RankDemoStrategy(AlphaStrategy):
    """Buy the highest ranked symbol and rebalance daily."""

    top_k: int = 2
    volume: int = 100

    def on_init(self) -> None:
        self.write_log("策略初始化完成")

    def on_trade(self, trade: TradeData) -> None:
        pass

    def on_bars(self, bars: dict[str, BarData]) -> None:
        if not bars:
            return

        ranked = sorted(bars.keys(), key=lambda s: bars[s].close_price, reverse=True)

        for vt_symbol in ranked:
            target = self.volume if vt_symbol in ranked[:self.top_k] else 0
            self.set_target(vt_symbol, target)

        self.execute_trading(bars, price_add=0.001)
'''


def build_lab() -> AlphaLab:
    """
    Create a synthetic lab with deterministic bar data.
    """
    if LAB_PATH.exists():
        shutil.rmtree(LAB_PATH)

    lab = AlphaLab(str(LAB_PATH))

    for symbol in SYMBOLS:
        code = symbol.split(".")[0]

        rows: list[dict] = []
        for i in range(DAYS):
            dt = datetime.fromordinal(START.toordinal() + i)

            if code.endswith("1"):
                price = 100.0 + (i % 7) * 0.5
            elif code.endswith("2"):
                price = 100.0 + (6 - i % 7) * 0.5
            else:
                price = 100.0 + (i % 5) * 0.25

            rows.append({
                "datetime": dt,
                "open": price,
                "high": price + 1,
                "low": price - 1,
                "close": price,
                "volume": 100000,
                "turnover": 100000 * price,
                "open_interest": 0.0,
            })

        pl.DataFrame(rows).write_parquet(
            LAB_PATH.joinpath("daily").joinpath(f"{symbol}.parquet")
        )

    for symbol in SYMBOLS:
        lab.add_contract_setting(
            vt_symbol=symbol,
            long_rate=0.0005,
            short_rate=0.0005,
            size=1,
            pricetick=0.01
        )

    return lab


def main() -> int:
    print("=" * 60)
    print("策略管理 - 参数优化端到端验证")
    print("=" * 60)

    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)

    WORK_DIR.mkdir(parents=True)

    print("\n[1/4] 构建合成数据...")
    build_lab()

    print("\n[2/4] 初始化引擎并注册策略...")
    engine = StrategyManagerEngine.__new__(StrategyManagerEngine)
    engine.base_path = WORK_DIR
    engine.strategy_dir = WORK_DIR.joinpath("strategies")
    engine.strategy_dir.mkdir(parents=True, exist_ok=True)
    engine.setting_path = engine.base_path.joinpath("strategies.json")
    engine.recorder = BacktestRecorder(engine.base_path)
    engine.strategies = {}
    engine.load_setting()

    path = engine.create_strategy_file("rank_demo", STRATEGY_SOURCE)
    engine.register_strategy(
        name="rank_demo",
        module_name="rank_demo",
        class_name="RankDemoStrategy",
        file_path=str(path)
    )

    print("\n[3/4] 执行参数优化（top_k × volume 穷举）...")
    setting = OptimizationSetting()
    setting.add_parameter("top_k", 1, 2, 1)
    setting.add_parameter("volume", 50, 100, 50)
    setting.set_target("total_return")

    runs = engine.run_optimization(
        name="rank_demo",
        lab_path=str(LAB_PATH),
        vt_symbols=SYMBOLS,
        interval=Interval.DAILY,
        start=START,
        end=datetime.fromordinal(START.toordinal() + DAYS - 1),
        optimization_setting=setting,
        capital=1_000_000,
        max_workers=2
    )

    print(f"\n      优化完成，共 {len(runs)} 组参数")

    print("\n[4/4] 验证落盘记录...")
    index = engine.recorder.load_index()

    ok = True
    print(f"      索引条目数: {len(index)} (期望 {len(runs)})")
    ok = ok and len(index) == len(runs)

    for run in runs:
        run_id = run["run_id"]
        setting_str = run.get("setting")
        ret = run.get("total_return")
        print(f"      {run_id[:20]}  top_k={setting_str.get('top_k')}  volume={setting_str.get('volume')}  收益率={ret:.4f}%")

        target_dir = engine.recorder.get_run_dir(run_id)
        stats_file = target_dir.joinpath("stats.json")
        ok = ok and stats_file.exists()

    print("\n" + "=" * 60)
    print("验证结果:", "全部通过" if ok else "存在失败")
    print("=" * 60)

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
