"""AI Agent chat and editable MySQL message routes."""

from fastapi import APIRouter, Depends, HTTPException, Path

from backend.schemas import (
    AIChatMessage,
    AIChatMessageListResponse,
    AIChatMessageUpdate,
    AIAgentChatRequest,
    AIAgentChatResponse,
)
from backend.services.auth import require_auth
from backend.services.ai_agent import chat
from database import ai_messages_repo

router = APIRouter(
    tags=["AI Agent"],
    dependencies=[Depends(require_auth)],
)


@router.post("/ai-agent/chat", response_model=AIAgentChatResponse)
def ai_agent_chat(request: AIAgentChatRequest) -> AIAgentChatResponse:
    return chat(request.message, request.account_id)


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
