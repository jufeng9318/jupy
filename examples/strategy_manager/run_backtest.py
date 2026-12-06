"""
End to end verification of the strategy manager.

Creates a synthetic lab on disk, registers a strategy, runs a real backtest
through the engine and verifies that the run is persisted and reproducible.

Run with:
    python examples/strategy_manager/run_backtest.py
"""

import shutil
import sys
from pathlib import Path
from datetime import datetime

import polars as pl

from vnpy.trader.constant import Interval
from vnpy.alpha.lab import AlphaLab

from vnpy.strategy_manager.engine import StrategyManagerEngine
from vnpy.strategy_manager.recorder import BacktestRecorder


WORK_DIR: Path = Path(__file__).parent.joinpath("workspace")
LAB_PATH: Path = WORK_DIR.joinpath("lab")
SYMBOLS: list[str] = ["600000.SSE", "600001.SSE", "600002.SSE"]
DAYS: int = 80
START: datetime = datetime(2020, 1, 1)

STRATEGY_SOURCE: str = '''"""
Demo alpha strategy used to verify the strategy manager.
"""

from vnpy.alpha.strategy.template import AlphaStrategy
from vnpy.trader.object import BarData, TradeData


class RankDemoStrategy(AlphaStrategy):
    """Buy the highest ranked symbol and rebalance daily."""

    top_k: int = 2
    volume: int = 100

    def on_init(self) -> None:
        """Strategy initialization callback"""
        self.write_log("策略初始化完成")

    def on_trade(self, trade: TradeData) -> None:
        """Trade execution callback"""
        pass

    def on_bars(self, bars: dict[str, BarData]) -> None:
        """Bar slice callback"""
        if not bars:
            return

        # Rank symbols by close price as a stand-in for a model signal
        ranked: list[str] = sorted(
            bars.keys(),
            key=lambda s: bars[s].close_price,
            reverse=True
        )

        for vt_symbol in ranked:
            self.set_target(vt_symbol, self.volume if vt_symbol in ranked[:self.top_k] else 0)

        self.execute_trading(bars, price_add=0.001)
'''


def build_lab() -> AlphaLab:
    """
    Create a synthetic lab with deterministic bar and signal data.
    """
    if LAB_PATH.exists():
        shutil.rmtree(LAB_PATH)

    lab = AlphaLab(str(LAB_PATH))

    rows: list[dict] = []

    for symbol in SYMBOLS:
        code = symbol.split(".")[0]
        base = 100.0

        for i in range(DAYS):
            dt = START.fromordinal(START.toordinal() + i)

            # Deterministic oscillating price so ranking changes over time
            price = base + (i % 7) * 0.5 + (1 if code.endswith("1") else 0)
            if code.endswith("2"):
                price = base + (6 - i % 7) * 0.5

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

    df = pl.DataFrame(rows)
    df.write_parquet(LAB_PATH.joinpath("daily").joinpath(f"{SYMBOLS[0]}.parquet"))

    # AlphaLab stores one file per symbol
    for symbol in SYMBOLS[1:]:
        code = symbol.split(".")[0]
        sub_rows: list[dict] = []

        for i in range(DAYS):
            dt = START.fromordinal(START.toordinal() + i)
            price = base_price(code, i)
            sub_rows.append({
                "datetime": dt,
                "open": price,
                "high": price + 1,
                "low": price - 1,
                "close": price,
                "volume": 100000,
                "turnover": 100000 * price,
                "open_interest": 0.0,
            })

        pl.DataFrame(sub_rows).write_parquet(
            LAB_PATH.joinpath("daily").joinpath(f"{symbol}.parquet")
        )

    # Contract settings required by the backtest engine
    for symbol in SYMBOLS:
        lab.add_contract_setting(
            vt_symbol=symbol,
            long_rate=0.0005,
            short_rate=0.0005,
            size=1,
            pricetick=0.01
        )

    return lab


def base_price(code: str, i: int) -> float:
    """
    Deterministic price series per symbol.
    """
    base = 100.0

    if code.endswith("1"):
        return base + (i % 7) * 0.5
    if code.endswith("2"):
        return base + (6 - i % 7) * 0.5

    return base + (i % 5) * 0.25


def main() -> int:
    """
    Run the verification.
    """
    print("=" * 60)
    print("策略管理 - 端到端验证")
    print("=" * 60)

    if WORK_DIR.exists():
        shutil.rmtree(WORK_DIR)

    WORK_DIR.mkdir(parents=True)

    print("\n[1/6] 构建合成数据...")
    build_lab()
    print(f"      lab 路径: {LAB_PATH}")

    print("\n[2/6] 初始化引擎...")
    engine = StrategyManagerEngine.__new__(StrategyManagerEngine)
    engine.base_path = WORK_DIR
    engine.strategy_dir = WORK_DIR.joinpath("strategies")
    engine.strategy_dir.mkdir(parents=True, exist_ok=True)
    engine.setting_path = engine.base_path.joinpath("strategies.json")
    engine.recorder = BacktestRecorder(engine.base_path)
    engine.strategies = {}
    engine.load_setting()

    print("\n[3/6] 创建策略文件...")
    path = engine.create_strategy_file("rank_demo", STRATEGY_SOURCE)
    print(f"      策略文件: {path}")

    engine.register_strategy(
        name="rank_demo",
        module_name="rank_demo",
        class_name="RankDemoStrategy",
        file_path=str(path)
    )
    print(f"      已注册: {engine.get_strategy_names()}")

    print("\n[4/6] 加载策略类并反射参数...")
    cls = engine.load_strategy_class("rank_demo")
    params = engine.get_strategy_parameters("rank_demo")
    print(f"      类: {cls.__name__}")
    for key, info in params.items():
        print(f"      参数 {key} ({info['type']}) = {info['default']}")

    print("\n[5/6] 执行回测...")
    meta = engine.run_backtest(
        name="rank_demo",
        lab_path=str(LAB_PATH),
        vt_symbols=SYMBOLS,
        interval=Interval.DAILY,
        start=START,
        end=START.fromordinal(START.toordinal() + DAYS - 1),
        setting={"top_k": 2, "volume": 50},
        capital=1_000_000
    )

    print(f"      run_id: {meta['run_id']}")
    print(f"      状态: {meta['status']}")
    print(f"      总收益率: {meta.get('total_return', 0):.4f}%")
    print(f"      年化收益: {meta.get('annual_return', 0):.4f}%")
    print(f"      最大回撤: {meta.get('max_ddpercent', 0):.4f}%")
    print(f"      夏普比率: {meta.get('sharpe_ratio', 0):.4f}")
    print(f"      成交笔数: {meta.get('total_trade_count', 0)}")

    print("\n[6/6] 验证落盘产物...")
    run_dir = engine.recorder.get_run_dir(meta["run_id"])
    print(f"      运行目录: {run_dir}")

    ok = True

    for name in ["meta.json", "stats.json", "daily.parquet", "orders.csv", "trades.csv"]:
        target = run_dir.joinpath(name)
        exists = target.exists()
        size = target.stat().st_size if exists else 0
        print(f"      {name:16} {'OK' if exists else 'MISSING'}  ({size} bytes)")
        ok = ok and exists

    # Verify index
    index = engine.recorder.load_index()
    print(f"\n      索引条目数: {len(index)}")
    if index:
        print(f"      索引首条 run_id: {index[0]['run_id']}")
        print(f"      索引首条 收益率: {index[0].get('total_return')}")

    ok = ok and len(index) == 1

    # Verify reproducibility: run again and compare statistics
    print("\n[附加] 复现性验证（相同参数重跑）...")
    meta2 = engine.run_backtest(
        name="rank_demo",
        lab_path=str(LAB_PATH),
        vt_symbols=SYMBOLS,
        interval=Interval.DAILY,
        start=START,
        end=START.fromordinal(START.toordinal() + DAYS - 1),
        setting={"top_k": 2, "volume": 50},
        capital=1_000_000
    )

    same = meta.get("total_return") == meta2.get("total_return")
    print(f"      run1 收益率: {meta.get('total_return')}")
    print(f"      run2 收益率: {meta2.get('total_return')}")
    print(f"      结果一致: {'是' if same else '否'}")
    ok = ok and same

    index = engine.recorder.load_index()
    print(f"      索引条目数: {len(index)}")
    ok = ok and len(index) == 2

    print("\n" + "=" * 60)
    print("验证结果:", "全部通过" if ok else "存在失败")
    print("=" * 60)

    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
