"""
Backtest routes of the web service.
"""

import csv
import io
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from ..core.runtime import get_runtime
from ..security.ast_guard import SafetyError
from ..security.deps import get_current_user
from ..services import backtest_service, strategy_service
from ..schemas.backtest import BacktestRequest


router: APIRouter = APIRouter(prefix="/api/backtests", tags=["backtest"])


def get_recorder(user_id: str) -> Any:
    """
    Return the backtest recorder of the current user.
    """
    runtime = get_runtime()
    engine = runtime.get_strategy_engine(user_id)
    return engine.recorder


@router.post("")
async def run_backtest(
    request: BacktestRequest,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Start a backtest task in a dedicated process.
    """
    runtime = get_runtime()
    service = runtime.backtest_service

    payload: dict[str, Any] = backtest_service.build_request(
        name=request.strategy_name,
        lab_path=request.lab_path,
        vt_symbols=request.vt_symbols,
        interval=request.interval,
        start=request.start,
        end=request.end,
        signal_name=request.signal_name,
        setting=request.setting,
        capital=request.capital,
        risk_free=request.risk_free,
        annual_days=request.annual_days,
        benchmark_symbol=request.benchmark_symbol
    )

    try:
        return await service.start(user_id, payload)
    except SafetyError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=e.build_message()
        ) from e
    except FileNotFoundError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        ) from e


@router.get("/tasks")
def list_tasks(user_id: str = Depends(get_current_user)) -> list[dict[str, Any]]:
    """
    Return the backtest tasks of the current user.
    """
    return get_runtime().backtest_service.list_tasks(user_id)


@router.get("/tasks/{task_id}")
def get_task(task_id: str, user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return the state of a backtest task.
    """
    task = get_runtime().backtest_service.get_task(task_id)

    if task is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="找不到该回测任务"
        )

    return task.snapshot()


@router.post("/tasks/{task_id}/cancel")
def cancel_task(task_id: str, user_id: str = Depends(get_current_user)) -> dict[str, bool]:
    """
    Request the cancellation of a backtest task.
    """
    ok: bool = get_runtime().backtest_service.cancel(task_id)
    return {"ok": ok}


@router.get("/runs")
def list_runs(user_id: str = Depends(get_current_user)) -> list[dict[str, Any]]:
    """
    Return the backtest records of the current user.
    """
    runs: list[dict[str, Any]] = get_recorder(user_id).load_index()
    return runs


@router.get("/runs/{run_id}")
def get_run(run_id: str, user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return the meta of a backtest record.
    """
    meta: dict | None = get_recorder(user_id).load_run(run_id)

    if meta is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="找不到该回测记录"
        )

    return meta


@router.get("/runs/{run_id}/stats")
def get_stats(run_id: str, user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return the statistics of a backtest record.
    """
    stats: dict | None = get_recorder(user_id).load_stats(run_id)

    if stats is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="找不到该回测记录"
        )

    return stats


@router.get("/runs/{run_id}/daily")
def get_daily(run_id: str, user_id: str = Depends(get_current_user)) -> list[dict[str, Any]]:
    """
    Return the daily results of a backtest record.
    """
    daily = get_recorder(user_id).load_daily(run_id)

    if daily is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="找不到该回测记录"
        )

    rows: list[dict[str, Any]] = daily.to_dicts()
    return rows


def read_csv_file(path: Path) -> str:
    """
    Read a csv file of a backtest record.
    """
    if not path.exists():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="找不到该回测记录"
        )

    buffer: io.StringIO = io.StringIO()

    with open(path, encoding="UTF-8", newline="") as f:
        reader = csv.reader(f)

        for row in reader:
            buffer.write(",".join(row) + "\n")

    return buffer.getvalue()


@router.get("/runs/{run_id}/orders")
def get_orders(run_id: str, user_id: str = Depends(get_current_user)) -> StreamingResponse:
    """
    Return the order detail of a backtest record.
    """
    path: Path = get_recorder(user_id).get_run_dir(run_id).joinpath("orders.csv")
    content: str = read_csv_file(path)

    return StreamingResponse(
        iter([content]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{run_id}_orders.csv"'}
    )


@router.get("/runs/{run_id}/trades")
def get_trades(run_id: str, user_id: str = Depends(get_current_user)) -> StreamingResponse:
    """
    Return the trade detail of a backtest record.
    """
    path: Path = get_recorder(user_id).get_run_dir(run_id).joinpath("trades.csv")
    content: str = read_csv_file(path)

    return StreamingResponse(
        iter([content]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{run_id}_trades.csv"'}
    )


@router.get("/runs/{run_id}/chart")
def get_chart(run_id: str, user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return the performance chart of a backtest record.
    """
    daily = get_recorder(user_id).load_daily(run_id)

    if daily is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="找不到该回测记录"
        )

    rows: list[dict[str, Any]] = daily.to_dicts()

    return {
        "rows": rows,
        "columns": list(daily.columns),
    }


@router.delete("/runs/{run_id}")
def delete_run(run_id: str, user_id: str = Depends(get_current_user)) -> dict[str, bool]:
    """
    Delete a backtest record.
    """
    get_recorder(user_id).delete_run(run_id)
    return {"ok": True}


@router.get("/strategies/{name}/source")
def get_strategy_source(name: str, user_id: str = Depends(get_current_user)) -> dict[str, str]:
    """
    Return the source code of a strategy, used to verify the safety rules.
    """
    runtime = get_runtime()
    engine = runtime.get_strategy_engine(user_id)
    return {"source": strategy_service.read_source(engine, name)}
