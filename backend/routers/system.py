"""Authenticated operational health and service error routes."""

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from backend.services.auth import require_auth, resolve_workspace_owner_id
from backend.services.capability_hub import CapabilityHubError
from backend.services.ai_agent import AIAgentProviderError
from backend.services.error_diagnosis import diagnose_service_error
from backend.services.error_tracker import record_service_error
from database import DatabaseError
from database.database import check_database_connection, fetch_all
from database.error_logs_repo import (
    count_unresolved_by_service,
    list_service_errors,
    prune_service_errors,
    resolve_service_error,
)
from providers.whatsapp_web import check_bridge_health


router = APIRouter(prefix="/system", tags=["system"])


class ErrorDiagnosisRequest(BaseModel):
    provider_id: int | None = Field(default=None, ge=1)


@router.get("/modules")
def system_modules() -> dict[str, Any]:
    from backend.modules_registry import list_registered_modules

    return {"modules": list_registered_modules()}


@router.get("/health")
def system_health() -> dict[str, Any]:
    try:
        database_connected = check_database_connection()
    except DatabaseError as error:
        database_connected = False
        record_service_error("database", "health_check", error, severity="WARNING")

    gateway_circuits: list[dict[str, Any]] = []
    unresolved_errors: dict[str, int] = {}
    if database_connected:
        gateway_circuits = [
            {
                "provider_key": row["provider_key"],
                "circuit_open": bool(row["circuit_open"]),
                "consecutive_failures": int(row["consecutive_failures"]),
            }
            for row in fetch_all("external_traffic_rules", order_by="provider_key ASC")
        ]
        unresolved_errors = count_unresolved_by_service()

    bridge_reachable = check_bridge_health()
    return {
        "status": "ok" if database_connected and bridge_reachable else "degraded",
        "mysql": {"connected": database_connected},
        "wa_bridge": {"reachable": bridge_reachable},
        "gateway_circuits": gateway_circuits,
        "unresolved_errors": unresolved_errors,
    }


@router.get("/errors")
def system_errors(
    service_name: str | None = Query(default=None, max_length=128),
    resolved: bool | None = None,
    limit: int = Query(default=100, ge=1, le=500),
) -> dict[str, list[dict[str, Any]]]:
    return {
        "errors": list_service_errors(
            service_name=service_name,
            resolved=resolved,
            limit=limit,
        )
    }


@router.post("/errors/{error_id}/diagnose", response_model=None)
def diagnose_error(
    error_id: int,
    request: ErrorDiagnosisRequest | None = Body(default=None),
    owner_user_id: int | None = Query(default=None, ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any] | JSONResponse:
    workspace_owner_id = resolve_workspace_owner_id(current_user, owner_user_id)
    rows = list_service_errors(error_id=error_id, limit=1)
    if not rows:
        return JSONResponse(
            status_code=404,
            content={"error_code": "NOT_FOUND", "message": "Service error was not found."},
        )

    row = rows[0]
    safe_fields = {
        field: row.get(field)
        for field in (
            "service_name",
            "operation",
            "error_type",
            "error_message",
            "severity",
            "request_id",
            "created_at",
        )
    }
    if safe_fields["created_at"] is not None:
        safe_fields["created_at"] = str(safe_fields["created_at"])
    try:
        result = diagnose_service_error(
            safe_fields,
            owner_user_id=workspace_owner_id,
            provider_id=request.provider_id if request else None,
        )
    except CapabilityHubError as error:
        return JSONResponse(
            status_code=404 if error.error_code == "capability_unavailable" else 409,
            content={"error_code": error.error_code, "message": str(error)},
        )
    except AIAgentProviderError as error:
        return JSONResponse(
            status_code=502,
            content={"error_code": "AI_PROVIDER_ERR", "message": str(error)},
        )
    return {
        "error_id": error_id,
        "provider_name": result["provider_name"],
        "diagnosis": result["diagnosis"],
    }


@router.post("/errors/{error_id}/resolve")
def resolve_error(error_id: int) -> dict[str, Any]:
    if not resolve_service_error(error_id):
        raise HTTPException(status_code=404, detail="Service error was not found.")
    return {"id": error_id, "resolved": True}


@router.delete("/errors/prune")
def prune_errors(days: int = Query(default=14, ge=1, le=3650)) -> dict[str, int]:
    return {"deleted": prune_service_errors(days)}
