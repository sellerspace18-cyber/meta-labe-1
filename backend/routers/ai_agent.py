"""Read-only AI Agent chat route."""

from fastapi import APIRouter

from backend.schemas import AIAgentChatRequest, AIAgentChatResponse
from backend.services.ai_agent import chat

router = APIRouter(tags=["AI Agent"])


@router.post("/ai-agent/chat", response_model=AIAgentChatResponse)
def ai_agent_chat(request: AIAgentChatRequest) -> AIAgentChatResponse:
    return chat(request.message, request.account_id)
