"""
Live strategy run routes of the web service.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from vnpy.strategy_manager.engine import StrategyError

from ..core.runtime import get_runtime
from ..security.ast_guard import SafetyError
from ..security.deps import get_current_user, require_operator
from ..schemas.strategy_run import (
    StrategyRunCloneRequest,
    StrategyRunConfigUpdate,
    StrategyRunCreate,
    StrategyRunFromBacktestRequest,
    StrategyRunStartRequest,
)
from ..services.strategy_run_service import StrategyRunService


router: APIRouter = APIRouter(prefix="/api/strategy-runs", tags=["strategy-run"])


def get_service() -> StrategyRunService:
    """
    Return the live strategy run service of the runtime.
    """
    return get_runtime().strategy_run_service


def handle_error(error: Exception) -> HTTPException:
    """
    Convert a service error into a http error.
    """
    if isinstance(error, LookupError):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        )

    if isinstance(error, SafetyError):
        return HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=error.build_message(),
        )

    return HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=str(error),
    )


@router.get("")
def list_runs(user_id: str = Depends(get_current_user)) -> list[dict[str, Any]]:
    """
    Return the live strategy runs of the current user.
    """
    return get_service().list_runs(user_id)


@router.post("")
def create_run(
    request: StrategyRunCreate,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Create a new live strategy run on the paper gateway.
    """
    try:
        return get_service().create_run(user_id, request.model_dump())
    except (LookupError, ValueError, StrategyError, SafetyError) as e:
        raise handle_error(e) from e


@router.post("/from-backtest")
def create_run_from_backtest(
    request: StrategyRunFromBacktestRequest,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Create a strategy run from a successful backtest record.
    """
    try:
        return get_service().create_run_from_backtest(
            user_id, request.model_dump()
        )
    except (LookupError, ValueError, StrategyError, SafetyError) as e:
        raise handle_error(e) from e


@router.get("/overview")
def get_overview(
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Return the health overview of the current user's runs.
    """
    return get_service().get_overview(user_id)


@router.get("/{run_id}")
def get_run(
    run_id: str,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Return the state of a live strategy run.
    """
    try:
        from ..services.promotion_service import latest_summary

        snapshot: dict[str, Any] = get_service().get_run(user_id, run_id)
        snapshot["latest_promotion"] = latest_summary(
            user_id, candidate_run_id=run_id
        )
        return snapshot
    except (LookupError, ValueError, StrategyError, SafetyError) as e:
        raise handle_error(e) from e


@router.get("/{run_id}/reconciliation")
def get_reconciliation(
    run_id: str,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Return the strategy ledger reconciliation against the paper account.
    """
    try:
        return get_service().get_reconciliation(user_id, run_id)
    except (LookupError, ValueError, StrategyError, SafetyError) as e:
        raise handle_error(e) from e


@router.put("/{run_id}/config")
def update_run_config(
    run_id: str,
    request: StrategyRunConfigUpdate,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Update the configuration of a created run.
    """
    try:
        return get_service().update_run_config(
            user_id, run_id, request.model_dump(exclude_unset=True)
        )
    except (LookupError, ValueError, StrategyError, SafetyError) as e:
        raise handle_error(e) from e


@router.post("/{run_id}/clone")
def clone_run(
    run_id: str,
    request: StrategyRunCloneRequest | None = None,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Create a new run by copying the configuration of a run.
    """
    try:
        payload: dict[str, Any] = (
            request.model_dump(exclude_unset=True) if request is not None else {}
        )
        return get_service().clone_run(user_id, run_id, payload)
    except (LookupError, ValueError, StrategyError, SafetyError) as e:
        raise handle_error(e) from e


@router.post("/{run_id}/start")
def start_run(
    run_id: str,
    request: StrategyRunStartRequest | None = None,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Start a live strategy run.
    """
    try:
        confirm_restart: bool = bool(request.confirm_restart) if request else False
        return get_service().start_run(
            user_id, run_id, confirm_restart=confirm_restart
        )
    except (LookupError, ValueError, StrategyError, SafetyError) as e:
        raise handle_error(e) from e


@router.post("/{run_id}/stop-with-flatten")
def stop_with_flatten(
    run_id: str,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Stop a paper run and flatten its attributed positions.
    """
    try:
        return get_service().stop_with_flatten(user_id, run_id)
    except (LookupError, ValueError, StrategyError, SafetyError) as e:
        raise handle_error(e) from e


@router.post("/{run_id}/alerts/{alert_id}/ack")
def ack_alert(
    run_id: str,
    alert_id: str,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Acknowledge an active monitor alert of a run.
    """
    try:
        return get_service().ack_alert(user_id, run_id, alert_id)
    except (LookupError, ValueError, StrategyError, SafetyError) as e:
        raise handle_error(e) from e


@router.post("/{run_id}/pause")
def pause_run(
    run_id: str,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Pause a running strategy run.
    """
    try:
        return get_service().pause_run(user_id, run_id)
    except (LookupError, ValueError, StrategyError, SafetyError) as e:
        raise handle_error(e) from e


@router.post("/{run_id}/resume")
def resume_run(
    run_id: str,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Resume a paused strategy run.
    """
    try:
        return get_service().resume_run(user_id, run_id)
    except (LookupError, ValueError, StrategyError, SafetyError) as e:
        raise handle_error(e) from e


@router.post("/{run_id}/stop")
def stop_run(
    run_id: str,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Stop a running or paused strategy run.
    """
    try:
        return get_service().stop_run(user_id, run_id)
    except (LookupError, ValueError, StrategyError, SafetyError) as e:
        raise handle_error(e) from e


@router.delete("/{run_id}")
def delete_run(
    run_id: str,
    user_id: str = Depends(require_operator)
) -> dict[str, bool]:
    """
    Delete a non active strategy run.
    """
    try:
        return get_service().delete_run(user_id, run_id)
    except (LookupError, ValueError, StrategyError, SafetyError) as e:
        raise handle_error(e) from e
