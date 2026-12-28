"""
Backtest routes of the web service.
"""

import csv
import io
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from ..core.runtime import get_runtime
from ..security.ast_guard import SafetyError
from ..security.deps import get_current_user, require_operator
from ..services import backtest_service, strategy_service
from ..schemas.backtest import BacktestRequest, OptimizationRequest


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
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Start a backtest task in a dedicated process.
    """
    runtime = get_runtime()
    service = runtime.backtest_service

    payload: dict[str, Any] = backtest_service.build_request(
        name=request.strategy_name,
        lab_path=request.lab_path,
        lab_name=request.lab_name,
        vt_symbols=request.vt_symbols,
        interval=request.interval,
        start=request.start,
        end=request.end,
        signal_name=request.signal_name,
        setting=request.setting,
        capital=request.capital,
        risk_free=request.risk_free,
        annual_days=request.annual_days,
        benchmark_symbol=request.benchmark_symbol,
        timeout=request.timeout
    )

    try:
        return await service.start(user_id, payload)
    except SafetyError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=e.build_message()
        ) from e
    except (FileNotFoundError, ValueError) as e:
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
    Return the state of a backtest task of the current user.
    """
    task = get_runtime().backtest_service.get_task(task_id)

    if task is None or task.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="找不到该回测任务"
        )

    return task.snapshot()


@router.post("/tasks/{task_id}/cancel")
def cancel_task(task_id: str, user_id: str = Depends(require_operator)) -> dict[str, bool]:
    """
    Request the cancellation of a backtest task of the current user.
    """
    service = get_runtime().backtest_service
    task = service.get_task(task_id)

    if task is None or task.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="找不到该回测任务"
        )

    ok: bool = service.cancel(task_id)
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

    from ..services.promotion_service import latest_summary

    result: dict[str, Any] = dict(meta)
    result["strategy_runs"] = get_runtime().strategy_run_service.list_runs_by_backtest(
        user_id, run_id
    )
    result["latest_promotion"] = latest_summary(
        user_id, backtest_run_id=run_id
    )
    return result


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


@router.get("/runs/{run_id}/logs")
def get_logs(
    run_id: str,
    tail: int = 0,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Return the strategy log archived with a backtest record.
    """
    recorder = get_recorder(user_id)

    if recorder.load_run(run_id) is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="找不到该回测记录"
        )

    path: Path = recorder.get_run_dir(run_id).joinpath("logs.txt")

    if not path.exists():
        return {"run_id": run_id, "exists": False, "lines": [], "content": ""}

    with open(path, encoding="UTF-8") as f:
        lines: list[str] = [line.rstrip("\n") for line in f]

    if tail > 0:
        lines = lines[-tail:]

    return {
        "run_id": run_id,
        "exists": True,
        "lines": lines,
        "content": "\n".join(lines),
    }


@router.delete("/runs/{run_id}")
def delete_run(run_id: str, user_id: str = Depends(require_operator)) -> dict[str, bool]:
    """
    Delete a backtest record.
    """
    linked: list[dict[str, Any]] = get_runtime().strategy_run_service.list_runs_by_backtest(
        user_id, run_id
    )
    if linked:
        run_ids: str = "、".join(str(item.get("run_id", "")) for item in linked)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"该回测记录仍被运行实例引用（{run_ids}），请先删除运行实例",
        )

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


@router.get("/runs/{run_id}/source")
def get_run_source(
    run_id: str,
    user_id: str = Depends(get_current_user)
) -> dict[str, str]:
    """
    Return the source snapshot taken when the run was started.
    """
    meta: dict | None = get_recorder(user_id).load_run(run_id)

    if meta is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="找不到该回测记录"
        )

    return {
        "source": str(meta.get("source", "")),
        "source_hash": str(meta.get("source_hash", "")),
    }


@router.post("/runs/{run_id}/rerun")
async def rerun(
    run_id: str,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Start a new backtest with the parameters of an existing run.

    The source hash is recorded in the new run, so that a strategy edited
    after the original run can be detected when comparing both runs.
    """
    runtime = get_runtime()
    meta: dict | None = runtime.get_strategy_engine(user_id).recorder.load_run(run_id)

    if meta is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="找不到该回测记录"
        )

    if meta.get("status") == "running":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="该回测仍在运行，无法复跑"
        )

    payload: dict[str, Any] = backtest_service.build_request(
        name=str(meta["strategy_name"]),
        lab_path=str(meta.get("lab_path", "")),
        lab_name=str(meta.get("lab_name", "")),
        vt_symbols=list(meta.get("vt_symbols", [])),
        interval=str(meta.get("interval", "d")),
        start=datetime.fromisoformat(str(meta["start"])),
        end=datetime.fromisoformat(str(meta["end"])),
        signal_name=str(meta.get("signal_name", "")),
        setting=dict(meta.get("setting", {})),
        capital=int(meta.get("capital", 1_000_000)),
        risk_free=float(meta.get("risk_free", 0)),
        annual_days=int(meta.get("annual_days", 240)),
        benchmark_symbol=str(meta.get("benchmark_symbol", "")),
    )

    try:
        return await runtime.backtest_service.start(user_id, payload)
    except SafetyError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=e.build_message()
        ) from e
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        ) from e


@router.post("/optimize")
async def run_optimization(
    request: OptimizationRequest,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Start a parameter optimization task in a dedicated process.
    """
    if not request.params:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="请至少配置一个参数"
        )

    runtime = get_runtime()

    payload: dict[str, Any] = backtest_service.build_request(
        name=request.strategy_name,
        lab_path=request.lab_path,
        lab_name=request.lab_name,
        vt_symbols=request.vt_symbols,
        interval=request.interval,
        start=request.start,
        end=request.end,
        signal_name=request.signal_name,
        setting=request.setting,
        capital=request.capital,
        risk_free=request.risk_free,
        annual_days=request.annual_days,
        benchmark_symbol=request.benchmark_symbol,
        timeout=request.timeout
    )
    payload["target_name"] = request.target_name
    payload["params"] = dict(request.params)

    try:
        return await runtime.backtest_service.start_optimization(user_id, payload)
    except SafetyError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=e.build_message()
        ) from e
    except (FileNotFoundError, ValueError) as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        ) from e


@router.get("/optimizations/{optimization_id}")
def get_optimization(
    optimization_id: str,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Return the runs generated by a parameter optimization.
    """
    runs: list[dict[str, Any]] = [
        run for run in get_recorder(user_id).load_index()
        if run.get("optimization_id") == optimization_id
    ]

    return {
        "optimization_id": optimization_id,
        "runs": runs,
    }
