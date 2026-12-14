"""COD and waste analysis routes."""

from fastapi import APIRouter, HTTPException, Query

from api.schemas import CodWasteResponse, DatePreset
from services.reporting import cod_waste_radar

router = APIRouter(tags=["analysis"])


@router.get("/analysis/cod-waste", response_model=CodWasteResponse)
def cod_waste(
    date_preset: DatePreset = "last_7d",
    account_id: str | None = Query(default=None, max_length=64),
) -> CodWasteResponse:
    try:
        return CodWasteResponse(**cod_waste_radar(date_preset, account_id))
    except Exception as exc:
        raise HTTPException(status_code=503, detail="Analysis data could not be loaded from the database.") from exc
