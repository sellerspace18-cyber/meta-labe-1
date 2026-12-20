"""AI Agent chat and editable MySQL message routes."""

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from fastapi.responses import JSONResponse

from backend.schemas import (
    AIAnalysisRequest,
    AIAnalysisResponse,
    AIChatMessage,
    AIChatMessageListResponse,
    AIChatMessageUpdate,
    AIAgentChatRequest,
    AIAgentChatResponse,
)
from backend.services.auth import require_auth, resolve_workspace_owner_id
from backend.services.ai_agent import AIAgentProviderError, chat
from backend.services.ai_analyzer import analyze
from backend.services.capability_hub import CapabilityHubError
from database import ai_messages_repo

router = APIRouter(
    tags=["AI Agent"],
    dependencies=[Depends(require_auth)],
)


def _workspace_owner_id(
    owner_user_id: int | None = Query(default=None, ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> int:
    return resolve_workspace_owner_id(current_user, owner_user_id)


@router.post("/ai-agent/chat", response_model=AIAgentChatResponse)
def ai_agent_chat(
    request: AIAgentChatRequest,
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> AIAgentChatResponse:
    try:
        return chat(
            request.message,
            request.account_id,
            owner_user_id=workspace_owner_id,
            provider_id=request.provider_id,
        )
    except CapabilityHubError as error:
        raise HTTPException(
            status_code=503,
            detail={"error_code": error.error_code, "message": str(error)},
        ) from error
    except AIAgentProviderError as error:
        raise HTTPException(
            status_code=502,
            detail={"error_code": "META_API_ERR", "message": str(error)},
        ) from error


@router.post("/ai-agent/analyze", response_model=AIAnalysisResponse)
def ai_agent_analyze(
    request: AIAnalysisRequest,
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> AIAnalysisResponse | JSONResponse:
    try:
        return AIAnalysisResponse(**analyze(
            scope=request.scope,
            title=request.title,
            data=request.data,
            question=request.question,
            owner_user_id=workspace_owner_id,
            provider_id=request.provider_id,
        ))
    except CapabilityHubError as error:
        return JSONResponse(
            status_code=503,
            content={"error_code": error.error_code, "message": str(error)},
        )
    except AIAgentProviderError as error:
        return JSONResponse(
            status_code=502,
            content={"error_code": "META_API_ERR", "message": str(error)},
        )


@router.get("/ai-agent/messages", response_model=AIChatMessageListResponse)
def list_ai_agent_messages() -> AIChatMessageListResponse:
    return AIChatMessageListResponse(messages=ai_messages_repo.list_messages())


@router.patch("/ai-agent/messages/{message_id}", response_model=AIChatMessage)
def update_ai_agent_message(
    request: AIChatMessageUpdate,
    message_id: int = Path(..., ge=1),
) -> AIChatMessage:
    message = ai_messages_repo.update_message(
        message_id,
        request.model_dump(exclude_unset=True),
    )
    if message is None:
        raise HTTPException(status_code=404, detail="AI chat message was not found.")
    return AIChatMessage(**message)


@router.delete("/ai-agent/messages/{message_id}")
def delete_ai_agent_message(
    message_id: int = Path(..., ge=1),
) -> dict[str, bool]:
    if not ai_messages_repo.delete_message(message_id):
        raise HTTPException(status_code=404, detail="AI chat message was not found.")
    return {"deleted": True}
