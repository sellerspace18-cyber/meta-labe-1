from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query

from backend.schemas import TrafficPruneRequest, TrafficRuleUpdateRequest
from backend.services.auth import require_auth
from database.traffic_repo import (
    get_traffic_summary,
    list_traffic_logs,
    prune_old_traffic_logs,
    reset_circuit,
    update_traffic_rule,
)


router = APIRouter(prefix="/gateway", tags=["gateway"])


@router.get("/summary")
def gateway_summary(_: dict = Depends(require_auth)) -> dict:
    return {"providers": get_traffic_summary()}


@router.get("/logs")
def gateway_logs(
    _: dict = Depends(require_auth),
    provider_key: str | None = Query(default=None, max_length=64),
    direction: Literal["OUTBOUND", "INBOUND"] | None = None,
    success: bool | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
) -> dict:
    return {
        "logs": list_traffic_logs(
            provider_key=provider_key,
            direction=direction,
            success=success,
            limit=limit,
        )
    }


@router.patch("/rules/{provider_key}")
def gateway_rule_update(
    provider_key: str,
    values: TrafficRuleUpdateRequest,
    _: dict = Depends(require_auth),
) -> dict:
    return {"rule": update_traffic_rule(
        provider_key,
        enabled=values.enabled,
        max_per_minute=values.max_per_minute,
        max_per_hour=values.max_per_hour,
    )}


@router.post("/circuits/{provider_key}/reset")
def gateway_reset_circuit(
    provider_key: str,
    _: dict = Depends(require_auth),
) -> dict:
    return {"rule": reset_circuit(provider_key)}


@router.post("/logs/prune")
def gateway_prune_logs(
    values: TrafficPruneRequest,
    _: dict = Depends(require_auth),
) -> dict:
    return {"deleted": prune_old_traffic_logs(values.days)}
