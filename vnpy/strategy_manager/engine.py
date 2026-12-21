"""
Strategy management engine.

Provides strategy registration, dynamic loading, source reloading and
backtest dispatch for alpha style strategies.
"""

import ast
import sys
import json
import hashlib
import importlib
import importlib.util
import inspect
from pathlib import Path
from types import ModuleType
from typing import Any, cast
from datetime import datetime
from collections.abc import Callable
from functools import partial

import polars as pl

from vnpy.trader.engine import BaseEngine, MainEngine
from vnpy.event import EventEngine
from vnpy.trader.constant import Interval
from vnpy.trader.object import BarData
from vnpy.trader.utility import get_folder_path
from vnpy.trader.optimize import OptimizationSetting, run_bf_optimization, run_ga_optimization

from vnpy.alpha.lab import AlphaLab
from vnpy.alpha.strategy import BacktestingEngine
from vnpy.alpha.strategy.template import AlphaStrategy

from .recorder import BacktestCancelled, BacktestRecorder


STRATEGY_FILENAME: str = "strategies.json"
STRATEGY_DIR_NAME: str = "strategies"

# The intraday periods supported by the backtest, expressed in minutes
BACKTEST_PERIOD_MINUTES: dict[str, int] = {
    Interval.MINUTE.value: 1,
    "5m": 5,
    "15m": 15,
    Interval.HOUR.value: 60,
}


class StrategyError(Exception):
    """
    Raised when a strategy operation fails.
    """


def load_strategy_module(file_path: Path, module_name: str) -> ModuleType:
    """
    Load a strategy source file as an isolated module.

    The file is loaded by its path instead of its module name, so that a
    strategy named like a standard library or third party module (for
    example ``test``) still loads its own source code.
    """
    path: Path = Path(file_path)

    if not path.exists():
        raise StrategyError(f"策略文件不存在：{path}")

    # The key is unique per file, so that the strategies of different
    # users never overwrite each other in sys.modules
    digest: str = hashlib.md5(str(path.resolve()).encode("utf-8")).hexdigest()[:8]
    key: str = f"vnpy_strategy_{module_name}_{digest}"

    spec: Any = importlib.util.spec_from_file_location(key, path)
    if spec is None or spec.loader is None:
        raise StrategyError(f"无法加载策略文件：{path}")

    module: ModuleType = importlib.util.module_from_spec(spec)
    sys.modules[key] = module

    try:
        spec.loader.exec_module(module)
    except ImportError as e:
        sys.modules.pop(key, None)
        raise StrategyError(f"导入策略模块{module_name}失败：{e}") from e
    except Exception:
        sys.modules.pop(key, None)
        raise

    return module


def resolve_backtest_period(interval: Interval | str) -> tuple[str, Interval, int]:
    """
    Resolve the requested period into the stored interval and the number
    of minutes used to aggregate the stored minute bars.

    The alpha lab only stores the minute and the daily bars, so periods
    such as 5m, 15m and 1h are aggregated on the fly from minute bars.
    """
    value: str = (
        interval.value
        if isinstance(interval, Interval)
        else str(interval).strip().lower()
    )

    if value == Interval.DAILY.value:
        return value, Interval.DAILY, 1

    minutes: int | None = BACKTEST_PERIOD_MINUTES.get(value, None)
    if minutes is None:
        raise StrategyError(f"不支持的K线周期：{value}")

    return value, Interval.MINUTE, minutes


def aggregate_bars(bars: list[BarData], minutes: int) -> list[BarData]:
    """
    Aggregate minute bars into a longer intraday period.

    The bars are grouped by the start of the period they belong to, and
    the open price of the first bar is kept as the open price of the
    aggregated bar.
    """
    result: list[BarData] = []

    for bar in bars:
        bucket: datetime = bar.datetime.replace(
            minute=(bar.datetime.minute // minutes) * minutes,
            second=0,
            microsecond=0
        )

        if result and result[-1].datetime == bucket:
            last: BarData = result[-1]
            last.high_price = max(last.high_price, bar.high_price)
            last.low_price = min(last.low_price, bar.low_price)
            last.close_price = bar.close_price
            last.volume += bar.volume
            last.turnover += bar.turnover
            last.open_interest = bar.open_interest
            continue

        result.append(
            BarData(
                symbol=bar.symbol,
                exchange=bar.exchange,
                datetime=bucket,
                interval=bar.interval,
                gateway_name=bar.gateway_name,
                open_price=bar.open_price,
                high_price=bar.high_price,
                low_price=bar.low_price,
                close_price=bar.close_price,
                volume=bar.volume,
                turnover=bar.turnover,
                open_interest=bar.open_interest
            )
        )

    return result


def compute_data_fingerprint(
    lab: AlphaLab,
    vt_symbols: list[str],
    use_minute: bool
) -> str:
    """
    Build a short fingerprint of the stored data used by a backtest.

    The fingerprint only depends on the files and their modification time,
    so a rerun can tell whether the underlying data has changed.
    """
    folder: Path = lab.minute_path if use_minute else lab.daily_path
    digest = hashlib.sha1()

    for vt_symbol in sorted(vt_symbols):
        path: Path = folder.joinpath(f"{vt_symbol}.parquet")

        if not path.exists():
            continue

        stat = path.stat()
        digest.update(
            f"{vt_symbol}:{stat.st_size}:{int(stat.st_mtime)}".encode()
        )

    return digest.hexdigest()[:16]


def aggregate_signals(signal_df: pl.DataFrame, minutes: int) -> pl.DataFrame:
    """
    Align a minute level signal frame with the aggregated bar period.

    Every signal is moved to the start of the period it belongs to, and
    only the last signal of each period and contract is kept, so that
    the strategy can still find the signal of the current bar.
    """
    if signal_df.is_empty() or minutes <= 1:
        return signal_df

    return (
        signal_df
        .sort("datetime")
        .with_columns(
            pl.col("datetime").dt.truncate(f"{minutes}m").alias("datetime")
        )
        .group_by(["datetime", "vt_symbol"], maintain_order=True)
        .agg(pl.col("signal").last())
        .select(["datetime", "vt_symbol", "signal"])
    )


class AggregatedLab(AlphaLab):
    """
    Alpha lab aggregating the stored minute bars into a longer period.

    The alpha lab only stores the minute and the daily bars, so intraday
    periods such as 5m, 15m and 1h are built on the fly for backtesting
    without changing the storage format.
    """

    def __init__(self, lab_path: str | Path, period_minutes: int) -> None:
        """
        Constructor.
        """
        super().__init__(str(lab_path))
        self.period_minutes: int = period_minutes

    def load_bar_data(
        self,
        vt_symbol: str,
        interval: Interval | str,
        start: datetime | str,
        end: datetime | str
    ) -> list[BarData]:
        """
        Load the minute bars and aggregate them into the requested period.
        """
        bars: list[BarData] = super().load_bar_data(vt_symbol, interval, start, end)
        return aggregate_bars(bars, self.period_minutes)


class StrategyManagerEngine(BaseEngine):
    """
    Manages alpha strategies and backtest runs.
    """

    def __init__(
        self,
        main_engine: MainEngine | None = None,
        event_engine: EventEngine | None = None,
        base_path: str | Path | None = None,
        safety_validator: Callable[[str], None] | None = None
    ) -> None:
        """
        Constructor.
        """
        super().__init__(
            cast(MainEngine, main_engine),
            cast(EventEngine, event_engine),
            "strategy_manager"
        )

        if base_path is None:
            self.base_path: Path = get_folder_path("strategy_manager")
        else:
            self.base_path = Path(base_path)

        self.strategy_dir: Path = self.base_path.joinpath(STRATEGY_DIR_NAME)
        self.strategy_dir.mkdir(parents=True, exist_ok=True)

        self.setting_path: Path = self.base_path.joinpath(STRATEGY_FILENAME)
        self.recorder: BacktestRecorder = BacktestRecorder(self.base_path)

        # Optional hook validating the source code before it is persisted
        self.safety_validator: Callable[[str], None] | None = safety_validator

        self.strategies: dict[str, dict] = {}
        self.load_setting()

    # ------------------------------------------------------------------
    # Strategy registry
    # ------------------------------------------------------------------

    def load_setting(self) -> None:
        """
        Load the strategy registry from disk.
        """
        if not self.setting_path.exists():
            self.strategies = {}
            return

        try:
            with open(self.setting_path, encoding="UTF-8") as f:
                data: Any = json.load(f)
        except (json.JSONDecodeError, OSError):
            data = {}

        self.strategies = data if isinstance(data, dict) else {}

    def save_setting(self) -> None:
        """
        Save the strategy registry to disk.
        """
        from .recorder import write_json

        write_json(self.setting_path, self.strategies)

    def get_strategy_names(self) -> list[str]:
        """
        Return all registered strategy names.
        """
        return list(self.strategies.keys())

    def get_strategy(self, name: str) -> dict | None:
        """
        Return the registry entry of a strategy.
        """
        return self.strategies.get(name, None)

    def register_strategy(
        self,
        name: str,
        module_name: str,
        class_name: str,
        file_path: str = "",
        setting: dict | None = None
    ) -> dict:
        """
        Register a strategy into the registry.
        """
        if name in self.strategies:
            raise StrategyError(f"策略{name}已存在")

        entry: dict = {
            "name": name,
            "module_name": module_name,
            "class_name": class_name,
            "file_path": file_path,
            "setting": setting or {},
        }

        self.strategies[name] = entry
        self.save_setting()

        return entry

    def unregister_strategy(self, name: str) -> None:
        """
        Remove a strategy from the registry.
        """
        if name not in self.strategies:
            raise StrategyError(f"策略{name}不存在")

        del self.strategies[name]
        self.save_setting()

    def update_strategy_setting(self, name: str, setting: dict) -> None:
        """
        Update the default parameter setting of a strategy.
        """
        if name not in self.strategies:
            raise StrategyError(f"策略{name}不存在")

        self.strategies[name]["setting"] = setting
        self.save_setting()

    # ------------------------------------------------------------------
    # Source file handling
    # ------------------------------------------------------------------

    def get_strategy_file(self, name: str) -> Path:
        """
        Return the source file path of a strategy.
        """
        entry: dict | None = self.strategies.get(name, None)

        if not entry:
            raise StrategyError(f"策略{name}不存在")

        file_path: str = entry.get("file_path", "")

        if not file_path:
            raise StrategyError(f"策略{name}没有关联的源文件")

        return Path(file_path)

    def read_source(self, name: str) -> str:
        """
        Read the source code of a strategy.
        """
        path: Path = self.get_strategy_file(name)

        if not path.exists():
            raise StrategyError(f"策略文件不存在：{path}")

        with open(path, encoding="UTF-8") as f:
            return f.read()

    def write_source(self, name: str, source: str) -> None:
        """
        Write the source code of a strategy after a syntax check.
        """
        path: Path = self.get_strategy_file(name)
        self.check_syntax(source, path.name)
        self.run_safety_check(source)

        with open(path, mode="w+", encoding="UTF-8") as f:
            f.write(source)

    def check_syntax(self, source: str, filename: str = "strategy.py") -> None:
        """
        Check the syntax of source code and raise on error.
        """
        try:
            ast.parse(source, filename=filename)
        except SyntaxError as e:
            raise StrategyError(
                f"语法错误 第{e.lineno}行：{e.msg}"
            ) from e

    def run_safety_check(self, source: str) -> None:
        """
        Run the optional safety validator on the source code.

        getattr is used because some tests build the engine with __new__
        and never run the constructor.
        """
        validator: Callable[[str], None] | None = getattr(
            self, "safety_validator", None
        )

        if validator:
            validator(source)

    def create_strategy_file(self, name: str, source: str) -> Path:
        """
        Create a new strategy source file under the strategy folder.
        """
        file_name: str = f"{name}.py"
        path: Path = self.strategy_dir.joinpath(file_name)

        if path.exists():
            raise StrategyError(f"策略文件已存在：{path}")

        self.check_syntax(source, file_name)
        self.run_safety_check(source)

        with open(path, mode="w+", encoding="UTF-8") as f:
            f.write(source)

        return path

    # ------------------------------------------------------------------
    # Dynamic loading
    # ------------------------------------------------------------------

    def load_strategy_class(self, name: str) -> type[AlphaStrategy]:
        """
        Load the class object of a registered strategy.
        """
        entry: dict | None = self.strategies.get(name, None)

        if not entry:
            raise StrategyError(f"策略{name}不存在")

        module_name: str = entry.get("module_name", "")
        class_name: str = entry.get("class_name", "")

        if not module_name or not class_name:
            raise StrategyError(f"策略{name}缺少模块名或类名")

        if str(self.strategy_dir) not in sys.path:
            sys.path.append(str(self.strategy_dir))

        file_path: Path = Path(
            entry.get("file_path", "")
            or self.strategy_dir.joinpath(f"{module_name}.py")
        )

        # Load by file path, so a strategy named like a standard library
        # module is never shadowed by it
        module: ModuleType = load_strategy_module(file_path, module_name)

        if not hasattr(module, class_name):
            raise StrategyError(f"模块{module_name}中不存在类{class_name}")

        cls = getattr(module, class_name)

        if not (inspect.isclass(cls) and issubclass(cls, AlphaStrategy)):
            raise StrategyError(f"{class_name}不是AlphaStrategy的子类")

        return cls

    def reload_strategy(self, name: str) -> type[AlphaStrategy]:
        """
        Reload the source code of a strategy and return its class.
        """
        return self.load_strategy_class(name)

    def get_strategy_parameters(self, name: str) -> dict[str, Any]:
        """
        Reflect the editable parameters of a strategy class.

        Only class level attributes with a plain scalar type are treated
        as editable parameters.
        """
        cls: type[AlphaStrategy] = self.load_strategy_class(name)

        parameters: dict[str, Any] = {}

        for key, value in vars(cls).items():
            if key.startswith("_"):
                continue

            if isinstance(value, bool):
                parameters[key] = {"type": "bool", "default": value}
            elif isinstance(value, int):
                parameters[key] = {"type": "int", "default": value}
            elif isinstance(value, float):
                parameters[key] = {"type": "float", "default": value}
            elif isinstance(value, str):
                parameters[key] = {"type": "str", "default": value}

        return parameters

    def validate_setting(self, name: str, setting: dict) -> None:
        """
        Validate a parameter setting against the strategy class.

        The alpha strategy template silently drops unknown parameters, so
        unknown keys are reported here instead of being ignored.
        """
        cls: type[AlphaStrategy] = self.load_strategy_class(name)

        unknown: list[str] = []

        for key in setting:
            if not hasattr(cls, key):
                unknown.append(key)

        if unknown:
            raise StrategyError(
                f"策略{name}不支持以下参数：{', '.join(unknown)}"
            )

    # ------------------------------------------------------------------
    # Backtest
    # ------------------------------------------------------------------

    def run_backtest(
        self,
        name: str,
        lab_path: str,
        vt_symbols: list[str],
        interval: Interval | str,
        start: datetime,
        end: datetime,
        signal_name: str = "",
        setting: dict | None = None,
        capital: int = 1_000_000,
        risk_free: float = 0,
        annual_days: int = 240,
        benchmark_symbol: str = "",
        on_progress: Callable[[int, str], None] | None = None,
        should_stop: Callable[[], bool] | None = None,
        lab_name: str = "",
        optimization_id: str = ""
    ) -> dict:
        """
        Run a backtest and record the result.

        The interval supports 1m, 5m, 15m, 1h and d. The intraday periods
        are aggregated from the minute bars stored in the alpha lab.
        """
        cls: type[AlphaStrategy] = self.load_strategy_class(name)

        merged_setting: dict = dict(self.strategies[name].get("setting", {}))
        merged_setting.update(setting or {})

        self.validate_setting(name, merged_setting)

        period_value, base_interval, period_minutes = resolve_backtest_period(interval)

        lab: AlphaLab
        if period_minutes > 1:
            lab = AggregatedLab(lab_path, period_minutes)
        else:
            lab = AlphaLab(lab_path)

        signal_df = pl.DataFrame(
            schema={
                "datetime": pl.Datetime,
                "vt_symbol": pl.Utf8,
                "signal": pl.Float64
            }
        )

        if signal_name:
            loaded = lab.load_signal(signal_name)

            if loaded is None:
                raise StrategyError(f"找不到信号文件：{signal_name}")

            signal_df = aggregate_signals(loaded, period_minutes)

        engine = BacktestingEngine(lab)

        engine.set_parameters(
            vt_symbols=vt_symbols,
            interval=base_interval,
            start=start,
            end=end,
            capital=capital,
            risk_free=risk_free,
            annual_days=annual_days
        )

        engine.add_strategy(cls, merged_setting, signal_df)

        # Hook progress reporting and cancellation into the engine
        engine.on_progress = on_progress
        engine.should_stop = should_stop

        source: str = self.read_source(name)

        meta: dict = {
            "strategy_name": name,
            "strategy_class": cls.__name__,
            "lab_path": str(lab_path),
            "lab_name": lab_name,
            "signal_name": signal_name,
            "vt_symbols": list(vt_symbols),
            "interval": period_value,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "capital": capital,
            "risk_free": risk_free,
            "annual_days": annual_days,
            "setting": merged_setting,
            "benchmark_symbol": benchmark_symbol,
            "optimization_id": optimization_id,
            "source": source,
            "source_hash": hashlib.sha1(source.encode("utf-8")).hexdigest(),
            "data_hash": compute_data_fingerprint(
                lab, list(vt_symbols), base_interval != Interval.DAILY
            ),
        }

        def task() -> tuple[dict, Any, list, list]:
            engine.load_data()
            engine.run_backtesting()

            if engine.stop_requested():
                raise BacktestCancelled("回测已被用户取消")

            engine.calculate_result()
            stats: dict = engine.calculate_statistics()

            if on_progress:
                on_progress(100, "回测完成")

            return (
                stats,
                engine.daily_df,
                engine.get_all_orders(),
                engine.get_all_trades()
            )

        from .recorder import run_with_recorder

        return run_with_recorder(
            self.recorder,
            meta,
            task,
            logs_provider=lambda: list(engine.logs)
        )

    def run_optimization(
        self,
        name: str,
        lab_path: str,
        vt_symbols: list[str],
        interval: Interval | str,
        start: datetime,
        end: datetime,
        optimization_setting: OptimizationSetting,
        signal_name: str = "",
        capital: int = 1_000_000,
        risk_free: float = 0,
        annual_days: int = 240,
        benchmark_symbol: str = "",
        use_ga: bool = False,
        max_workers: int | None = None,
        output: Callable[[str], None] = print,
        lab_name: str = "",
        optimization_id: str = ""
    ) -> list[dict]:
        """
        Run parameter optimization and record each result.

        Each parameter combination is evaluated as a full backtest in a
        worker process, and the statistics are persisted as a run record.
        """
        cls: type[AlphaStrategy] = self.load_strategy_class(name)
        entry: dict = self.strategies[name]

        target_name: str = optimization_setting.target_name

        interval_value: str = interval.value if isinstance(interval, Interval) else str(interval)

        evaluate = partial(
            _evaluate_backtest,
            entry["module_name"],
            entry["class_name"],
            str(self.strategy_dir),
            str(lab_path),
            list(vt_symbols),
            interval_value,
            start.isoformat(),
            end.isoformat(),
            signal_name,
            capital,
            risk_free,
            annual_days,
        )

        key_func = partial(_extract_target, target_name)

        if use_ga:
            raw_results: list[dict] = cast(list[dict], run_ga_optimization(
                evaluate,
                optimization_setting,
                key_func,
                max_workers,
                output=output
            ))
        else:
            raw_results = cast(list[dict], run_bf_optimization(
                evaluate,
                optimization_setting,
                key_func,
                max_workers,
                output=output
            ))

        # Persist each result as an immutable run record
        runs: list[dict] = []
        source: str = self.read_source(name)

        for stats in raw_results:
            setting: dict = stats.pop("__setting__", {})

            meta: dict = {
                "strategy_name": name,
                "strategy_class": cls.__name__,
                "lab_path": str(lab_path),
                "lab_name": lab_name,
                "signal_name": signal_name,
                "vt_symbols": list(vt_symbols),
                "interval": interval_value,
                "start": start.isoformat(),
                "end": end.isoformat(),
                "capital": capital,
                "risk_free": risk_free,
                "annual_days": annual_days,
                "setting": setting,
                "benchmark_symbol": benchmark_symbol,
                "optimization_target": target_name,
                "optimization_id": optimization_id,
                "source": source,
                "source_hash": hashlib.sha1(source.encode("utf-8")).hexdigest(),
            }

            run_id: str = self.recorder.generate_run_id()
            self.recorder.start_run(run_id, meta)
            final: dict = self.recorder.finish_run(run_id, stats=stats)
            runs.append(final)

        return runs


def _extract_target(target_name: str, result: dict) -> float:
    """
    Extract the optimization target value from a statistics dict.

    Module-level so that it can be pickled by the multiprocessing worker.
    """
    value: Any = result.get(target_name, 0)

    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _evaluate_backtest(
    module_name: str,
    class_name: str,
    strategy_dir: str,
    lab_path: str,
    vt_symbols: list[str],
    interval_value: str,
    start_iso: str,
    end_iso: str,
    signal_name: str,
    capital: int,
    risk_free: float,
    annual_days: int,
    setting: dict,
) -> dict:
    """
    Run a single backtest in a worker process and return its statistics.

    Module-level so that it can be pickled by the multiprocessing worker
    under the spawn start method on Windows.
    """
    if strategy_dir not in sys.path:
        sys.path.append(strategy_dir)

    file_path: Path = Path(strategy_dir).joinpath(f"{module_name}.py")
    module: ModuleType = load_strategy_module(file_path, module_name)

    cls: type[AlphaStrategy] = getattr(module, class_name)

    _, base_interval, period_minutes = resolve_backtest_period(interval_value)
    start: datetime = datetime.fromisoformat(start_iso)
    end: datetime = datetime.fromisoformat(end_iso)
    lab: AlphaLab
    if period_minutes > 1:
        lab = AggregatedLab(lab_path, period_minutes)
    else:
        lab = AlphaLab(lab_path)

    signal_df = pl.DataFrame(
        schema={
            "datetime": pl.Datetime,
            "vt_symbol": pl.Utf8,
            "signal": pl.Float64
        }
    )

    if signal_name:
        loaded = lab.load_signal(signal_name)

        if loaded is None:
            raise StrategyError(f"找不到信号文件：{signal_name}")

        signal_df = aggregate_signals(loaded, period_minutes)

    engine = BacktestingEngine(lab)
    engine.set_parameters(
        vt_symbols=vt_symbols,
        interval=base_interval,
        start=start,
        end=end,
        capital=capital,
        risk_free=risk_free,
        annual_days=annual_days
    )
    engine.add_strategy(cls, setting, signal_df)

    engine.load_data()
    engine.run_backtesting()
    engine.calculate_result()
    stats: dict = engine.calculate_statistics()

    # Embed the setting so the parent can attribute the result
    stats["__setting__"] = setting

    return stats
