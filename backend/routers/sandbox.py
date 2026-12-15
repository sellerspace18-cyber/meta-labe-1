"""Explicit Sandbox ad creation and availability routes."""

from fastapi import APIRouter

from backend.schemas import SandboxAdCreateResponse, SandboxStatusResponse
from backend.services.sandbox import create_sandbox_ad, sandbox_status

router = APIRouter(tags=["sandbox"])


@router.get("/sandbox/status", response_model=SandboxStatusResponse)
def get_sandbox_status() -> SandboxStatusResponse:
    return SandboxStatusResponse(**sandbox_status())


@router.post("/sandbox/ads", response_model=SandboxAdCreateResponse)
def post_sandbox_ad() -> SandboxAdCreateResponse:
    return SandboxAdCreateResponse(**create_sandbox_ad())
