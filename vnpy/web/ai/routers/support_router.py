"""
Customer support routes of the web service.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from vnpy.ai.errors import ModelError

from ...schemas.ai import SupportChatRequest
from ...security.deps import get_current_user
from ..services import support_service


router: APIRouter = APIRouter(prefix="/api/ai/support", tags=["support"])


@router.get("/status")
def get_status(user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return the status and the quick questions of the customer support.
    """
    return support_service.get_status(user_id)


@router.post("/chat")
async def chat(
    request: SupportChatRequest,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Answer one question of the user.
    """
    try:
        return await support_service.chat(
            user_id,
            request.message,
            session_id=request.session_id,
            page=request.page,
            context=request.context,
        )
    except KeyError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        ) from e
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        ) from e
    except ModelError as e:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=e.message
        ) from e
