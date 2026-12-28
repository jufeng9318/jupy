"""
Promotion readiness routes of the web service.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status

from vnpy.strategy_manager.engine import StrategyError

from ..schemas.promotion import (
    PromotionCheckRequest,
    PromotionRecordCreate,
    PromotionSettings,
)
from ..security.ast_guard import SafetyError
from ..security.deps import (
    CurrentUser,
    get_current_user,
    get_operator_actor,
    require_operator,
)
from ..services import promotion_service
from ..services.promotion_service import PromotionConflictError


router: APIRouter = APIRouter(prefix="/api/promotions", tags=["promotion"])


def handle_error(error: Exception) -> HTTPException:
    """
    Convert a promotion service error into a http error.
    """
    if isinstance(error, LookupError):
        return HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(error),
        )

    if isinstance(error, PermissionError):
        return HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=str(error),
        )

    if isinstance(error, PromotionConflictError):
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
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


@router.post("/checks")
def evaluate_checks(
    request: PromotionCheckRequest,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Evaluate promotion readiness checks for a strategy candidate.
    """
    try:
        return promotion_service.evaluate(user_id, request.model_dump())
    except (LookupError, ValueError, StrategyError, SafetyError) as e:
        raise handle_error(e) from e


@router.get("/settings")
def get_settings(
    user_id: str = Depends(get_current_user)
) -> dict[str, float | None]:
    """
    Return the promotion thresholds of the current user.
    """
    return promotion_service.load_settings(user_id)


@router.put("/settings")
def update_settings(
    request: PromotionSettings,
    user_id: str = Depends(require_operator)
) -> dict[str, float | None]:
    """
    Update the promotion thresholds of the current user.
    """
    try:
        return promotion_service.save_settings(
            user_id, request.model_dump(exclude_unset=True)
        )
    except ValueError as e:
        raise handle_error(e) from e


@router.post("")
def create_record(
    request: PromotionRecordCreate,
    actor: Annotated[CurrentUser, Depends(get_operator_actor)]
) -> dict[str, Any]:
    """
    Persist an immutable promotion acceptance record.
    """
    try:
        return promotion_service.create_record(
            actor.user_id, request.model_dump(), actor.role
        )
    except (LookupError, ValueError, PermissionError, StrategyError, SafetyError) as e:
        raise handle_error(e) from e


@router.get("")
def list_records(
    strategy_name: str = "",
    backtest_run_id: str = "",
    candidate_run_id: str = "",
    user_id: str = Depends(get_current_user)
) -> list[dict[str, Any]]:
    """
    Return the promotion records of the current user.
    """
    return promotion_service.list_records(
        user_id,
        strategy_name=strategy_name,
        backtest_run_id=backtest_run_id,
        candidate_run_id=candidate_run_id,
    )


@router.get("/{promotion_id}")
def get_record(
    promotion_id: str,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Return one promotion record of the current user.
    """
    try:
        return promotion_service.get_record(user_id, promotion_id)
    except LookupError as e:
        raise handle_error(e) from e
