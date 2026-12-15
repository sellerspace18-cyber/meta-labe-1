"""Application information and diagnostics route."""

from fastapi import APIRouter, Request

from backend.schemas import APIEndpoint, AppInfoResponse
from backend.services.info import app_info

router = APIRouter(tags=["application information"])


def _registered_endpoints(request: Request) -> list[APIEndpoint]:
    endpoints = [
        APIEndpoint(path=path, methods=sorted(method.upper() for method in operations))
        for path, operations in request.app.openapi()["paths"].items()
        if path.startswith("/api/")
    ]
    return sorted(endpoints, key=lambda endpoint: (endpoint.path, endpoint.methods))


@router.get("/info", response_model=AppInfoResponse)
def get_info(request: Request) -> AppInfoResponse:
    return AppInfoResponse(
        **app_info(),
        endpoints=_registered_endpoints(request),
    )
