"""Authenticated read and demo-management endpoints for Meta hierarchy data."""

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status

from backend.schemas.meta_hierarchy import (
    MetaBreakdownAnalyticsRow,
    MetaBreakdownExtractRequest,
    MetaBreakdownExtractionResponse,
    MetaBreakdownGroup,
    MetaDemoResetResponse,
    MetaDemoSeedResponse,
    MetaEnvironment,
    MetaEntityLevel,
    MetaHierarchySummary,
    MetaHierarchySyncRequest,
    MetaHierarchySyncResponse,
    MetaAnalyticsDiagnosticsResponse,
    MetaPerformanceRow,
    MetaNodeType,
    MetaTreeExtractRequest,
    MetaTreeExtractionResponse,
    MetaCrudNodeType,
    MetaLocalNodeCreate,
    MetaLocalNodeDuplicate,
    MetaLocalNodeUpdate,
)
from backend.services import (
    meta_analytics,
    meta_demo_seeder,
    meta_hierarchy,
    meta_hierarchy_sync,
)
from backend.services.auth import (
    require_auth,
    resolve_workspace_owner_id,
)
from backend.services.meta_requirements import (
    check_extraction_readiness,
    get_meta_requirements_catalog,
)
from backend.services.meta_tree_extractor import (
    extract_meta_node,
    get_stored_meta_tree,
)
from database import meta_hierarchy_repo
router = APIRouter(prefix="/meta-hierarchy", tags=["Meta Hierarchy"])
_DECIMAL_BREAKDOWN_FIELDS = ("spend", "ctr", "cpc", "cpm")


def _workspace_owner_id(
    owner_user_id: int | None = Query(default=None, ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> int:
    return resolve_workspace_owner_id(current_user, owner_user_id)


def _decimal_text(value: Any) -> str | None:
    if value is None:
        return None
    return format(value, "f") if isinstance(value, Decimal) else str(value)


def _local_node_result(node: dict[str, Any]) -> dict[str, Any]:
    return {
        key: _decimal_text(value) if isinstance(value, Decimal) else value
        for key, value in node.items()
    }


def _raise_local_node_error(error: Exception) -> None:
    if isinstance(error, meta_hierarchy_repo.MetaHierarchyNodeNotFoundError):
        raise HTTPException(status_code=404, detail=str(error)) from error
    if isinstance(error, ValueError):
        raise HTTPException(status_code=422, detail=str(error)) from error
    raise error


@router.post(
    "/nodes/{node_type}",
    status_code=status.HTTP_201_CREATED,
)
def create_local_node(
    node_type: MetaCrudNodeType,
    request: MetaLocalNodeCreate,
    workspace_owner_id: int = Depends(_workspace_owner_id),
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    try:
        node = meta_hierarchy.create_local_node(
            node_type,
            request.environment,
            workspace_owner_id,
            current_user,
            request.parent_id,
            request.model_dump(
                exclude={"environment", "parent_id"},
                exclude_unset=True,
            ),
        )
    except (ValueError, meta_hierarchy_repo.MetaHierarchyNodeNotFoundError) as error:
        _raise_local_node_error(error)
    return {
        "storage": "local_mysql",
        "node": _local_node_result(node),
    }


@router.patch("/nodes/{node_type}/{node_id}")
def update_local_node(
    node_type: MetaCrudNodeType,
    node_id: str = Path(..., min_length=1, max_length=128),
    request: MetaLocalNodeUpdate = ...,
    environment: MetaEnvironment = "production",
    workspace_owner_id: int = Depends(_workspace_owner_id),
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    try:
        node = meta_hierarchy.update_local_node(
            node_type,
            node_id,
            environment,
            workspace_owner_id,
            current_user,
            request.model_dump(exclude_unset=True),
        )
    except (ValueError, meta_hierarchy_repo.MetaHierarchyNodeNotFoundError) as error:
        _raise_local_node_error(error)
    return {
        "storage": "local_mysql",
        "node": _local_node_result(node),
    }


@router.post("/nodes/{node_type}/{node_id}/duplicate")
def duplicate_local_node(
    node_type: MetaCrudNodeType,
    node_id: str = Path(..., min_length=1, max_length=128),
    request: MetaLocalNodeDuplicate = ...,
    environment: MetaEnvironment = "production",
    workspace_owner_id: int = Depends(_workspace_owner_id),
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    try:
        node, counts = meta_hierarchy.duplicate_local_node(
            node_type,
            node_id,
            environment,
            workspace_owner_id,
            current_user,
            request.include_children,
        )
    except (ValueError, meta_hierarchy_repo.MetaHierarchyNodeNotFoundError) as error:
        _raise_local_node_error(error)
    return {
        "storage": "local_mysql",
        "node": _local_node_result(node),
        "include_children": request.include_children,
        "created_counts": counts,
    }


@router.delete("/nodes/{node_type}/{node_id}")
def delete_local_node(
    node_type: MetaCrudNodeType,
    node_id: str = Path(..., min_length=1, max_length=128),
    environment: MetaEnvironment = "production",
    workspace_owner_id: int = Depends(_workspace_owner_id),
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    try:
        counts = meta_hierarchy.delete_local_node(
            node_type,
            node_id,
            environment,
            workspace_owner_id,
            current_user,
        )
    except (ValueError, meta_hierarchy_repo.MetaHierarchyNodeNotFoundError) as error:
        _raise_local_node_error(error)
    return {
        "storage": "local_mysql",
        "node_type": node_type,
        "node_id": node_id,
        "deleted_counts": counts,
    }


@router.get("/requirements")
def requirements(
    node_type: MetaNodeType | None = None,
    target_id: str | None = Query(default=None, max_length=128),
    provider_id: int | None = Query(default=None, ge=1),
    environment: MetaEnvironment = "production",
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    catalog = get_meta_requirements_catalog()
    result: dict[str, Any] = {"requirements": catalog}
    if node_type is not None:
        result["readiness"] = check_extraction_readiness(
            node_type,
            target_id,
            provider_id,
            environment=environment,
            owner_user_id=workspace_owner_id,
        )
    return result


@router.post("/extract", response_model=MetaTreeExtractionResponse)
def extract_node(
    request: MetaTreeExtractRequest,
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    result = extract_meta_node(
        node_type=request.node_type,
        target_id=request.target_id,
        provider_id=request.provider_id,
        environment=request.environment,
        include_children=request.include_children,
        include_insights=request.include_insights,
        date_preset=request.date_preset,
        owner_user_id=workspace_owner_id,
    )
    return {
        "status": result["status"],
        "counts": result["counts"],
        "data": result["extracted_node"],
        "extracted_node": result["extracted_node"],
        "errors": result["errors"],
    }


@router.get("/tree")
def stored_tree(
    environment: MetaEnvironment = "production",
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    return get_stored_meta_tree(
        environment,
        business_id,
        ad_account_id,
        workspace_owner_id,
    )


@router.get("/businesses")
def businesses(
    environment: MetaEnvironment = "production",
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    return meta_hierarchy.list_businesses(environment, workspace_owner_id)


@router.get("/ad-accounts")
def ad_accounts(
    environment: MetaEnvironment = "production",
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    return meta_hierarchy.list_ad_accounts(
        environment,
        business_id,
        workspace_owner_id,
    )


@router.get("/pages")
def pages(
    environment: MetaEnvironment = "production",
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    return meta_hierarchy.list_pages(
        environment,
        business_id,
        workspace_owner_id,
    )


@router.get("/campaigns")
def campaigns(
    environment: MetaEnvironment = "production",
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    return meta_hierarchy.list_campaigns(
        environment,
        business_id,
        ad_account_id,
        workspace_owner_id,
    )


@router.get("/adsets")
def adsets(
    environment: MetaEnvironment = "production",
    campaign_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    return meta_hierarchy.list_adsets(
        environment,
        campaign_id,
        ad_account_id,
        business_id,
        workspace_owner_id,
    )


@router.get("/ads")
def ads(
    environment: MetaEnvironment = "production",
    adset_id: str | None = Query(default=None, min_length=1, max_length=128),
    campaign_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    return meta_hierarchy.list_ads(
        environment,
        adset_id,
        campaign_id,
        ad_account_id,
        business_id,
        workspace_owner_id,
    )


@router.get("/insights")
def insights(
    environment: MetaEnvironment = "production",
    entity_level: MetaEntityLevel | None = None,
    entity_id: str | None = Query(default=None, min_length=1, max_length=128),
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    date_start: str | None = Query(default=None, min_length=10, max_length=10),
    date_stop: str | None = Query(default=None, min_length=10, max_length=10),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    return meta_hierarchy.list_insights(
        environment,
        entity_level,
        entity_id,
        business_id,
        ad_account_id,
        date_start,
        date_stop,
        owner_user_id=workspace_owner_id,
    )


@router.get("/breakdowns")
def breakdowns(
    environment: MetaEnvironment = "production",
    breakdown_group: MetaBreakdownGroup | None = None,
    entity_level: MetaEntityLevel | None = None,
    entity_id: str | None = Query(default=None, min_length=1, max_length=128),
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    date_start: str | None = Query(default=None, min_length=10, max_length=10),
    date_stop: str | None = Query(default=None, min_length=10, max_length=10),
    limit: int = Query(default=500, ge=1, le=500),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    rows = meta_hierarchy.list_insight_breakdowns(
        environment,
        breakdown_group=breakdown_group,
        entity_level=entity_level,
        entity_id=entity_id,
        business_id=business_id,
        ad_account_id=ad_account_id,
        date_start=date_start,
        date_stop=date_stop,
        limit=limit,
        owner_user_id=workspace_owner_id,
    )
    return [
        {
            **row,
            **{
                field: _decimal_text(row.get(field))
                for field in _DECIMAL_BREAKDOWN_FIELDS
            },
        }
        for row in rows
    ]


@router.get("/summary", response_model=list[MetaHierarchySummary])
def summary(
    environment: MetaEnvironment = "production",
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    entity_level: MetaEntityLevel = "campaign",
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    return meta_hierarchy.get_hierarchy_summary(
        environment,
        business_id,
        entity_level,
        workspace_owner_id,
    )


@router.post("/demo/seed", response_model=MetaDemoSeedResponse)
def seed_demo(
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> MetaDemoSeedResponse:
    return MetaDemoSeedResponse(
        **meta_demo_seeder.seed_meta_demo_data(workspace_owner_id),
    )


@router.delete("/demo/reset", response_model=MetaDemoResetResponse)
def reset_demo(
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> MetaDemoResetResponse:
    return MetaDemoResetResponse(
        **meta_demo_seeder.reset_meta_demo_data(workspace_owner_id),
    )


@router.post("/sync", response_model=MetaHierarchySyncResponse)
def sync_hierarchy(
    request: MetaHierarchySyncRequest,
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    return meta_hierarchy_sync.sync_meta_hierarchy(
        environment=request.environment,
        business_ids=request.business_ids,
        provider_id=request.provider_id,
        date_preset=request.date_preset,
        levels=request.levels,
        breakdown_groups=request.breakdown_groups,
        owner_user_id=workspace_owner_id,
    )


@router.get(
    "/analytics/performance",
    response_model=list[MetaPerformanceRow],
)
def performance(
    environment: MetaEnvironment = "demo",
    entity_level: MetaEntityLevel = "campaign",
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    date_start: str | None = Query(default=None, min_length=10, max_length=10),
    date_stop: str | None = Query(default=None, min_length=10, max_length=10),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    return meta_analytics.get_performance_breakdown(
        environment,
        entity_level,
        business_id,
        ad_account_id,
        date_start,
        date_stop,
        workspace_owner_id,
    )


@router.get(
    "/analytics/breakdowns",
    response_model=list[MetaBreakdownAnalyticsRow],
)
def breakdown_analytics(
    environment: MetaEnvironment = "demo",
    breakdown_group: MetaBreakdownGroup = Query(...),
    entity_level: MetaEntityLevel = "campaign",
    entity_id: str | None = Query(default=None, min_length=1, max_length=128),
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    rows = meta_analytics.get_breakdown_summary(
        environment,
        breakdown_group,
        entity_level,
        entity_id,
        business_id,
        ad_account_id,
        workspace_owner_id,
    )
    return [
        {
            **row,
            **{
                field: _decimal_text(row.get(field))
                for field in _DECIMAL_BREAKDOWN_FIELDS
            },
        }
        for row in rows
    ]


@router.post(
    "/extract-breakdowns",
    response_model=MetaBreakdownExtractionResponse,
)
def extract_breakdowns(
    request: MetaBreakdownExtractRequest,
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    return meta_hierarchy_sync.extract_meta_breakdowns(
        environment=request.environment,
        ad_account_id=request.ad_account_id,
        entity_id=request.entity_id,
        entity_level=request.entity_level,
        breakdown_groups=request.breakdown_groups,
        provider_id=request.provider_id,
        date_preset=request.date_preset,
        owner_user_id=workspace_owner_id,
    )


@router.get(
    "/analytics/diagnostics",
    response_model=MetaAnalyticsDiagnosticsResponse,
)
def diagnostics(
    environment: MetaEnvironment = "demo",
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    return meta_analytics.diagnose_hierarchy_data(
        environment,
        workspace_owner_id,
    )
