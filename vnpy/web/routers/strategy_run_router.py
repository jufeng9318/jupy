"""
Live strategy run routes of the web service.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from vnpy.strategy_manager.engine import StrategyError

from ..core.runtime import get_runtime
from ..security.ast_guard import SafetyError
from ..security.deps import get_current_user, require_operator
from ..schemas.strategy_run import StrategyRunCreate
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


@router.get("/{run_id}")
def get_run(
    run_id: str,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Return the state of a live strategy run.
    """
    try:
        return get_service().get_run(user_id, run_id)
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


@router.post("/{run_id}/start")
def start_run(
    run_id: str,
    user_id: str = Depends(require_operator)
) -> dict[str, Any]:
    """
    Start a live strategy run.
    """
    try:
        return get_service().start_run(user_id, run_id)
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
