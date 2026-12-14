"""Privacy-safe AI analyst route. It accepts no free text or customer data."""

from fastapi import APIRouter, HTTPException

from ai.client import AIClientError
from api.schemas import AIAnalysisRequest, AIAnalysisResponse
from data.repo import MySQLError
from services.ai_analysis import analyze_ads

router = APIRouter(tags=["AI analyst"])


@router.post("/ai/analyze", response_model=AIAnalysisResponse)
def analyze(request: AIAnalysisRequest) -> AIAnalysisResponse:
    try:
        return AIAnalysisResponse(**analyze_ads(request.date_preset, request.account_id))
    except AIClientError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
    except (MySQLError, ValueError) as exc:
        raise HTTPException(status_code=503, detail="AI analysis could not be prepared from stored data.") from exc
