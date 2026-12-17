"""Authenticated endpoints for Data Noyau metric snapshots and analysis."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Query

from backend.schemas.data_noyau import (
    DataNoyauEntityLevel,
    DataNoyauEnvironment,
    DemoTimelineResponse,
    SnapshotCaptureRequest,
    SnapshotDeltaResponse,
)
from backend.services import data_noyau
from database import data_noyau_repo


router = APIRouter(prefix="/data-noyau", tags=["Data Noyau"])


@router.post("/snapshots/capture")
def capture_snapshots(request: SnapshotCaptureRequest) -> dict[str, Any]:
    return data_noyau.capture_snapshot_from_hierarchy(
        environment=request.environment,
        entity_level=request.entity_level,
        bucket_label=request.bucket_label,
        business_id=request.business_id,
        ad_account_id=request.ad_account_id,
    )


@router.get("/snapshots")
def snapshots(
    environment: DataNoyauEnvironment = "production",
    entity_level: DataNoyauEntityLevel | None = None,
    entity_id: str | None = Query(default=None, min_length=1, max_length=128),
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    bucket_label: str | None = Query(default=None, min_length=1, max_length=32),
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[dict[str, Any]]:
    return data_noyau_repo.list_snapshots(
        environment,
        entity_level,
        entity_id,
        business_id,
        ad_account_id,
        bucket_label,
        since,
        until,
        limit,
    )


@router.get("/delta", response_model=SnapshotDeltaResponse)
def delta(
    environment: DataNoyauEnvironment = "production",
    entity_level: DataNoyauEntityLevel = "campaign",
    entity_id: str = Query(..., min_length=1, max_length=128),
) -> dict[str, Any]:
    previous, latest = data_noyau_repo.get_latest_snapshot_pair(
        environment,
        entity_level,
        entity_id,
    )
    if latest is None:
        raise HTTPException(status_code=404, detail="No snapshots found for entity.")
    return {
        "environment": environment,
        "entity_level": entity_level,
        "entity_id": entity_id,
        "previous": previous,
        "latest": latest,
        "delta": data_noyau.compute_snapshot_delta(previous, latest),
    }


@router.get("/compare/entities")
def compare_entities(
    environment: DataNoyauEnvironment = "production",
    entity_level: DataNoyauEntityLevel = "campaign",
    entity_ids: list[str] = Query(..., min_length=2),
) -> dict[str, Any]:
    return data_noyau.compare_entities(environment, entity_level, entity_ids)


@router.get("/compare/windows")
def compare_windows(
    environment: DataNoyauEnvironment = "production",
    entity_level: DataNoyauEntityLevel = "campaign",
    entity_id: str = Query(..., min_length=1, max_length=128),
    bucket_a: str = Query(..., min_length=1, max_length=32),
    bucket_b: str = Query(..., min_length=1, max_length=32),
) -> dict[str, Any]:
    return data_noyau.compare_windows(
        environment,
        entity_level,
        entity_id,
        bucket_a,
        bucket_b,
    )


@router.get("/analysis-pack")
def analysis_pack(
    environment: DataNoyauEnvironment = "production",
    entity_level: DataNoyauEntityLevel = "campaign",
    entity_id: str = Query(..., min_length=1, max_length=128),
) -> dict[str, Any]:
    result = data_noyau.build_analysis_pack(environment, entity_level, entity_id)
    if result is None:
        raise HTTPException(status_code=404, detail="No snapshots found for entity.")
    return result


@router.post("/demo/timeline/seed", response_model=DemoTimelineResponse)
def seed_demo_timeline() -> dict[str, Any]:
    return data_noyau.seed_demo_timeline()


@router.delete("/demo/timeline/reset", response_model=DemoTimelineResponse)
def reset_demo_timeline() -> dict[str, Any]:
    return data_noyau.reset_demo_timeline()
