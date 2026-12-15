"""Health and safety status routes."""

from fastapi import APIRouter, Depends

from backend.schemas import EmergencyStopResponse, HealthResponse, SafetyStatus
from backend.services.auth import require_auth
from backend.services.health import activate_emergency_stop, application_status

router = APIRouter(tags=["health and safety"])


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="meta-lab-api")


@router.get("/status", response_model=SafetyStatus, dependencies=[Depends(require_auth)])
def status() -> SafetyStatus:
    return SafetyStatus(**application_status(check_database=True))


@router.post(
    "/emergency-stop",
    response_model=EmergencyStopResponse,
    dependencies=[Depends(require_auth)],
)
def emergency_stop() -> EmergencyStopResponse:
    return EmergencyStopResponse(**activate_emergency_stop())
