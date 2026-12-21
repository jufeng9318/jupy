"""
Backtest run recorder.

Persists every backtest run into an immutable directory, so that results
remain reproducible and comparable across sessions.

Layout under the trader directory:

    strategy_manager/
    ├── strategies.json          # strategy registry
    └── runs/
        ├── index.json            # run index
        └── <run_id>/
            ├── stats.json        # full statistics snapshot
            ├── daily.parquet     # daily mark-to-market result
            ├── orders.csv        # order detail
            ├── trades.csv        # trade detail
            └── meta.json         # run configuration and outcome
"""

import os
import json
import csv
import time
import uuid
import shutil
import traceback
from pathlib import Path
from datetime import datetime, date
from typing import Any
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import polars as pl

from vnpy.trader.object import OrderData, TradeData
from vnpy.trader.utility import get_folder_path


RUN_STATUS_RUNNING: str = "running"
RUN_STATUS_SUCCESS: str = "success"
RUN_STATUS_FAILED: str = "failed"
RUN_STATUS_CANCELLED: str = "cancelled"

INDEX_FILENAME: str = "index.json"


class BacktestCancelled(Exception):
    """
    Raised when a running backtest is cancelled by the user.
    """


@contextmanager
def _file_lock(path: Path) -> Iterator[None]:
    """
    Serialize the read-modify-write cycles of the index file across
    processes.
    """
    lock_path: Path = path.with_name(f"{path.name}.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)

    with open(lock_path, mode="a+b") as lock_file:
        try:
            if os.name == "nt":
                import msvcrt

                lock_file.seek(0)
                while True:
                    try:
                        msvcrt.locking(lock_file.fileno(), msvcrt.LK_LOCK, 1)
                        break
                    except OSError:
                        time.sleep(0.01)
            else:
                import fcntl

                # The attributes below are only defined on posix platforms,
                # an untyped alias keeps the check platform independent.
                fcntl_any: Any = fcntl
                fcntl_any.flock(lock_file.fileno(), fcntl_any.LOCK_EX)

            yield
        finally:
            try:
                if os.name == "nt":
                    import msvcrt

                    lock_file.seek(0)
                    msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl

                    fcntl_any = fcntl
                    fcntl_any.flock(lock_file.fileno(), fcntl_any.LOCK_UN)
            except OSError:
                pass


def _json_default(obj: Any) -> Any:
    """
    Fallback encoder for types that json module does not handle natively.
    """
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()

    if isinstance(obj, pl.DataFrame):
        return obj.to_dicts()

    if isinstance(obj, (set, frozenset)):
        return sorted(obj)

    if hasattr(obj, "item"):
        try:
            return obj.item()
        except (ValueError, AttributeError):
            pass

    if hasattr(obj, "value"):
        return obj.value

    return str(obj)


def to_jsonable(data: Any) -> Any:
    """
    Recursively convert data into json serializable types.
    """
    if data is None or isinstance(data, (str, bool, int, float)):
        return data

    if isinstance(data, (datetime, date)):
        return data.isoformat()

    if isinstance(data, dict):
        return {str(k): to_jsonable(v) for k, v in data.items()}

    if isinstance(data, (list, tuple)):
        return [to_jsonable(v) for v in data]

    if isinstance(data, pl.DataFrame):
        return data.to_dicts()

    if hasattr(data, "item"):
        try:
            return to_jsonable(data.item())
        except (ValueError, AttributeError):
            pass

    if hasattr(data, "value"):
        return to_jsonable(data.value)

    return str(data)


def write_json(path: Path, data: Any) -> None:
    """
    Write json file with a fallback encoder.

    The content is written into a temporary file first and then moved into
    place, so that a crash never leaves a truncated document behind.
    """
    path.parent.mkdir(parents=True, exist_ok=True)

    temp_path: Path = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")

    try:
        with open(temp_path, mode="w+", encoding="UTF-8") as f:
            json.dump(
                to_jsonable(data),
                f,
                indent=4,
                ensure_ascii=False,
                default=_json_default
            )

        os.replace(temp_path, path)
    finally:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)


class BacktestRecorder:
    """
    Records backtest runs into persistent storage.
    """

    def __init__(self, base_path: str | Path | None = None) -> None:
        """
        Constructor.
        """
        if base_path is None:
            self.base_path: Path = get_folder_path("strategy_manager")
        else:
            self.base_path = Path(base_path)

        self.runs_path: Path = self.base_path.joinpath("runs")
        self.runs_path.mkdir(parents=True, exist_ok=True)

    @property
    def index_path(self) -> Path:
        """
        Path of the run index file.
        """
        return self.runs_path.joinpath(INDEX_FILENAME)

    def generate_run_id(self) -> str:
        """
        Generate a unique run id.
        """
        stamp: str = datetime.now().strftime("%Y%m%d_%H%M%S")
        return f"{stamp}_{uuid.uuid4().hex[:8]}"

    def load_index(self) -> list[dict]:
        """
        Load the run index, newest run first.
        """
        if not self.index_path.exists():
            return []

        try:
            with open(self.index_path, encoding="UTF-8") as f:
                data: Any = json.load(f)
        except (json.JSONDecodeError, OSError):
            return []

        if not isinstance(data, list):
            return []

        return data

    def save_index(self, runs: list[dict]) -> None:
        """
        Save the run index.
        """
        write_json(self.index_path, runs)

    def update_index(self, entry: dict) -> None:
        """
        Insert or replace an index entry.
        """
        with _file_lock(self.index_path):
            runs: list[dict] = self.load_index()

            for i, run in enumerate(runs):
                if run.get("run_id") == entry.get("run_id"):
                    runs[i] = entry
                    break
            else:
                runs.insert(0, entry)

            self.save_index(runs)

    def get_run_dir(self, run_id: str) -> Path:
        """
        Return the directory of a specific run.
        """
        return self.runs_path.joinpath(run_id)

    def load_run(self, run_id: str) -> dict | None:
        """
        Load the meta of a specific run.
        """
        meta_path: Path = self.get_run_dir(run_id).joinpath("meta.json")

        if not meta_path.exists():
            return None

        with open(meta_path, encoding="UTF-8") as f:
            data: Any = json.load(f)

        return data if isinstance(data, dict) else None

    def load_stats(self, run_id: str) -> dict | None:
        """
        Load the statistics of a specific run.
        """
        stats_path: Path = self.get_run_dir(run_id).joinpath("stats.json")

        if not stats_path.exists():
            return None

        with open(stats_path, encoding="UTF-8") as f:
            data: Any = json.load(f)

        return data if isinstance(data, dict) else None

    def load_daily(self, run_id: str) -> pl.DataFrame | None:
        """
        Load the daily result of a specific run.
        """
        daily_path: Path = self.get_run_dir(run_id).joinpath("daily.parquet")

        if not daily_path.exists():
            return None

        return pl.read_parquet(daily_path)

    def start_run(self, run_id: str, meta: dict) -> Path:
        """
        Create the run directory and write the initial meta.
        """
        run_dir: Path = self.get_run_dir(run_id)

        if run_dir.exists():
            shutil.rmtree(run_dir)

        run_dir.mkdir(parents=True)

        meta = dict(meta)
        meta["run_id"] = run_id
        meta["status"] = RUN_STATUS_RUNNING
        meta["start_time"] = datetime.now().isoformat()

        write_json(run_dir.joinpath("meta.json"), meta)

        self.update_index(self.build_index_entry(meta))

        return run_dir

    def build_index_entry(self, meta: dict) -> dict:
        """
        Build a lightweight index entry from run meta.
        """
        return {
            "run_id": meta.get("run_id"),
            "strategy_name": meta.get("strategy_name"),
            "strategy_class": meta.get("strategy_class"),
            "status": meta.get("status"),
            "start_time": meta.get("start_time"),
            "end_time": meta.get("end_time"),
            "total_return": meta.get("total_return"),
            "annual_return": meta.get("annual_return"),
            "max_ddpercent": meta.get("max_ddpercent"),
            "sharpe_ratio": meta.get("sharpe_ratio"),
            "total_trade_count": meta.get("total_trade_count"),
            "lab_name": meta.get("lab_name"),
            "optimization_id": meta.get("optimization_id"),
            "setting": meta.get("setting"),
        }

    def finish_run(
        self,
        run_id: str,
        stats: dict | None = None,
        daily_df: pl.DataFrame | None = None,
        orders: list[OrderData] | None = None,
        trades: list[TradeData] | None = None,
        logs: list[str] | None = None,
        error: str | None = None,
        status: str | None = None
    ) -> dict:
        """
        Finalize a run by writing all artifacts and updating the index.
        """
        run_dir: Path = self.get_run_dir(run_id)

        meta: dict = {}
        meta_path: Path = run_dir.joinpath("meta.json")

        if meta_path.exists():
            with open(meta_path, encoding="UTF-8") as f:
                meta = json.load(f)

        stats = stats or {}

        # Write statistics
        write_json(run_dir.joinpath("stats.json"), stats)

        # Write daily result
        if daily_df is not None and not daily_df.is_empty():
            daily_df.write_parquet(run_dir.joinpath("daily.parquet"))

        # Write order and trade detail
        if orders is not None:
            self._write_orders(run_dir.joinpath("orders.csv"), orders)

        if trades is not None:
            self._write_trades(run_dir.joinpath("trades.csv"), trades)

        # Write the log of the strategy, so that a broken strategy can be
        # diagnosed from the record instead of only from the error message
        log_count: int = 0

        if logs is not None:
            log_count = self._write_logs(run_dir.joinpath("logs.txt"), logs)

        # Update meta
        meta["end_time"] = datetime.now().isoformat()
        meta["status"] = status or (
            RUN_STATUS_FAILED if error else RUN_STATUS_SUCCESS
        )
        meta["error"] = error
        meta["log_count"] = log_count

        for key, value in stats.items():
            meta[key] = to_jsonable(value)

        write_json(meta_path, meta)

        self.update_index(self.build_index_entry(meta))

        return meta

    def _write_orders(self, path: Path, orders: list[OrderData]) -> None:
        """
        Write order detail into csv file.
        """
        fields: list[str] = [
            "vt_orderid", "vt_symbol", "direction", "offset",
            "type", "price", "volume", "traded", "status", "datetime"
        ]

        with open(path, mode="w+", encoding="UTF-8", newline="") as f:
            writer: Any = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()

            for order in orders:
                writer.writerow({
                    "vt_orderid": order.vt_orderid,
                    "vt_symbol": order.vt_symbol,
                    "direction": order.direction.value if order.direction else "",
                    "offset": order.offset.value,
                    "type": order.type.value,
                    "price": order.price,
                    "volume": order.volume,
                    "traded": order.traded,
                    "status": order.status.value,
                    "datetime": order.datetime.isoformat() if order.datetime else "",
                })

    def _write_trades(self, path: Path, trades: list[TradeData]) -> None:
        """
        Write trade detail into csv file.
        """
        fields: list[str] = [
            "vt_tradeid", "vt_orderid", "vt_symbol", "direction",
            "offset", "price", "volume", "datetime"
        ]

        with open(path, mode="w+", encoding="UTF-8", newline="") as f:
            writer: Any = csv.DictWriter(f, fieldnames=fields)
            writer.writeheader()

            for trade in trades:
                writer.writerow({
                    "vt_tradeid": trade.vt_tradeid,
                    "vt_orderid": trade.vt_orderid,
                    "vt_symbol": trade.vt_symbol,
                    "direction": trade.direction.value if trade.direction else "",
                    "offset": trade.offset.value,
                    "price": trade.price,
                    "volume": trade.volume,
                    "datetime": trade.datetime.isoformat() if trade.datetime else "",
                })

    def _write_logs(self, path: Path, logs: list[str]) -> int:
        """
        Write the log of the strategy into a text file.
        """
        with open(path, mode="w+", encoding="UTF-8") as f:
            for line in logs:
                f.write(f"{line}\n")

        return len(logs)

    def delete_run(self, run_id: str) -> bool:
        """
        Delete a run and its index entry.
        """
        run_dir: Path = self.get_run_dir(run_id)

        if run_dir.exists():
            shutil.rmtree(run_dir)

        with _file_lock(self.index_path):
            runs: list[dict] = self.load_index()
            remaining: list[dict] = [r for r in runs if r.get("run_id") != run_id]

            if len(remaining) != len(runs):
                self.save_index(remaining)

        return True


def mark_stale_runs(base_path: str | Path, error: str) -> int:
    """
    Mark the runs left in the running state as failed.

    A run in the running state can only be left behind by a process that
    died without finalizing it, for example after a service restart.
    """
    recorder: BacktestRecorder = BacktestRecorder(base_path)
    count: int = 0

    for entry in recorder.load_index():
        if entry.get("status") != RUN_STATUS_RUNNING:
            continue

        run_id: str = str(entry.get("run_id"))
        meta: dict = recorder.load_run(run_id) or {}

        meta["status"] = RUN_STATUS_FAILED
        meta["error"] = error
        meta["end_time"] = datetime.now().isoformat()

        write_json(recorder.get_run_dir(run_id).joinpath("meta.json"), meta)
        recorder.update_index(recorder.build_index_entry(meta))
        count += 1

    return count


def run_with_recorder(
    recorder: BacktestRecorder,
    meta: dict,
    task: Callable[[], tuple[dict, pl.DataFrame | None, list, list]],
    logs_provider: Callable[[], list[str]] | None = None
) -> dict:
    """
    Execute a backtest task and persist the outcome.

    Any exception raised by the task is captured into the run meta instead
    of being propagated, so that a failed backtest still leaves a record.

    The log provider is used to archive the log of the strategy, also
    when the task fails, so that a broken strategy can be diagnosed from
    the record itself.
    """
    run_id: str = recorder.generate_run_id()
    recorder.start_run(run_id, meta)

    def collect_logs() -> list[str]:
        """
        Read the log of the strategy without failing the run.
        """
        if logs_provider is None:
            return []

        try:
            return list(logs_provider())
        except Exception:
            return []

    try:
        stats, daily_df, orders, trades = task()
    except BacktestCancelled as exc:
        recorder.finish_run(
            run_id,
            status=RUN_STATUS_CANCELLED,
            logs=collect_logs(),
            error=str(exc)
        )
        exc.run_id = run_id  # type: ignore[attr-defined]
        raise
    except Exception:
        recorder.finish_run(
            run_id,
            error=traceback.format_exc(),
            logs=collect_logs()
        )
        raise

    return recorder.finish_run(
        run_id,
        stats=stats,
        daily_df=daily_df,
        orders=orders,
        trades=trades,
        logs=collect_logs()
    )
