"""
AI routes of the web service.

The routes are the thin layer of the web service, the behaviour lives in
the ai service and in the shared tool layer, so that the web panel and
the MCP server always behave the same.
"""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from vnpy.ai.agent import AgentEvent
from vnpy.ai.errors import ModelError

from ...core.runtime import peek_runtime
from ...security.ast_guard import SafetyError
from ...security.deps import get_current_user
from ..services import ai_service
from ...schemas.ai import (
    AiChatRequest,
    AiConfigUpdate,
    AiProposalDecision,
    AiSessionCreate,
)


router: APIRouter = APIRouter(prefix="/api/ai", tags=["ai"])


@router.get("/status")
def get_status(user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return the status of the AI assistant.
    """
    config = ai_service.get_config(user_id)

    return {
        "available": config.configured,
        "enabled": True,
        "configured": config.configured,
        "message": "" if config.configured else "尚未配置模型服务，请先在AI设置中填写接口地址、密钥和模型名称",
        "config": config.safe_dict(),
        "tools": ai_service.list_tools(user_id),
    }


@router.get("/settings")
def get_settings(user_id: str = Depends(get_current_user)) -> dict[str, Any]:
    """
    Return the configuration of the model service.
    """
    return ai_service.get_config(user_id).safe_dict()


@router.put("/settings")
def save_settings(
    request: AiConfigUpdate,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Save the configuration of the model service.
    """
    return ai_service.save_config(user_id, request.model_dump())


@router.get("/tools")
def list_tools(user_id: str = Depends(get_current_user)) -> list[dict[str, Any]]:
    """
    Return the tools available to the AI assistant.
    """
    return ai_service.list_tools(user_id)


@router.get("/sessions")
def list_sessions(user_id: str = Depends(get_current_user)) -> list[dict[str, Any]]:
    """
    Return the sessions of the current user.
    """
    return ai_service.get_sessions(user_id)


@router.post("/sessions")
def create_session(
    request: AiSessionCreate,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Create a new AI session.
    """
    return ai_service.new_session(
        user_id,
        title=request.title,
        allow_write=request.allow_write,
    )


@router.get("/sessions/{session_id}")
def get_session(
    session_id: str,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Return a single session with its messages.
    """
    try:
        return ai_service.get_session(user_id, session_id)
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


@router.delete("/sessions/{session_id}")
def delete_session(
    session_id: str,
    user_id: str = Depends(get_current_user)
) -> dict[str, bool]:
    """
    Delete a session of the current user.
    """
    try:
        ai_service.delete_session(user_id, session_id)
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

    return {"ok": True}


@router.post("/sessions/{session_id}/chat")
async def chat(
    session_id: str,
    request: AiChatRequest,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Run one turn of the conversation.
    """
    def on_event(event: AgentEvent) -> None:
        runtime = peek_runtime()

        if runtime is None:
            return

        runtime.hub.broadcast_to_user(user_id, {
            "type": "ai",
            "key": session_id,
            "data": event.to_dict(),
        })

    try:
        return await ai_service.chat(
            user_id,
            session_id,
            request.message,
            allow_write=request.allow_write,
            context=request.context,
            on_event=on_event,
        )
    except ai_service.AiUnavailable as e:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(e)
        ) from e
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


@router.get("/sessions/{session_id}/proposals")
def list_proposals(
    session_id: str,
    user_id: str = Depends(get_current_user)
) -> list[dict[str, Any]]:
    """
    Return the proposals of a session.
    """
    try:
        return ai_service.get_proposals(user_id, session_id)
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


@router.post("/sessions/{session_id}/proposals/{proposal_id}/approve")
def approve_proposal(
    session_id: str,
    proposal_id: str,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Apply a proposal to the strategy registry.
    """
    try:
        return {
            "proposal": ai_service.approve_proposal(
                user_id, session_id, proposal_id
            )
        }
    except KeyError as e:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(e)
        ) from e
    except SafetyError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=e.build_message()
        ) from e
    except ValueError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        ) from e


@router.post("/sessions/{session_id}/proposals/{proposal_id}/reject")
def reject_proposal(
    session_id: str,
    proposal_id: str,
    request: AiProposalDecision,
    user_id: str = Depends(get_current_user)
) -> dict[str, Any]:
    """
    Reject a proposal.
    """
    try:
        return {
            "proposal": ai_service.reject_proposal(
                user_id, session_id, proposal_id, request.reason
            )
        }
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


@router.get("/audit")
def get_audit(
    session_id: str = "",
    user_id: str = Depends(get_current_user)
) -> list[dict[str, Any]]:
    """
    Return the safety audit entries of the current user.
    """
    return ai_service.get_audit(user_id, session_id)
