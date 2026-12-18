"""Authenticated read and demo-management endpoints for Meta hierarchy data."""

from typing import Any

from fastapi import APIRouter, Depends, Query

from backend.schemas.meta_hierarchy import (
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
)
from backend.services import (
    meta_analytics,
    meta_demo_seeder,
    meta_hierarchy,
    meta_hierarchy_sync,
)
from backend.services.meta_requirements import (
    check_extraction_readiness,
    get_meta_requirements_catalog,
)
from backend.services.meta_tree_extractor import (
    extract_meta_node,
    get_stored_meta_tree,
)
from backend.services.auth import require_auth


router = APIRouter(prefix="/meta-hierarchy", tags=["Meta Hierarchy"])


@router.get("/requirements")
def requirements(
    node_type: MetaNodeType | None = None,
    target_id: str | None = Query(default=None, max_length=128),
    provider_id: int | None = Query(default=None, ge=1),
    environment: MetaEnvironment = "production",
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    catalog = get_meta_requirements_catalog()
    result: dict[str, Any] = {"requirements": catalog}
    if node_type is not None:
        result["readiness"] = check_extraction_readiness(
            node_type,
            target_id,
            provider_id,
            environment=environment,
        )
    return result


@router.post("/extract", response_model=MetaTreeExtractionResponse)
def extract_node(
    request: MetaTreeExtractRequest,
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    result = extract_meta_node(
        node_type=request.node_type,
        target_id=request.target_id,
        provider_id=request.provider_id,
        environment=request.environment,
        include_children=request.include_children,
        include_insights=request.include_insights,
        date_preset=request.date_preset,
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
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    return get_stored_meta_tree(environment, business_id, ad_account_id)


@router.get("/businesses")
def businesses(
    environment: MetaEnvironment = "production",
) -> list[dict[str, Any]]:
    return meta_hierarchy.list_businesses(environment)


@router.get("/ad-accounts")
def ad_accounts(
    environment: MetaEnvironment = "production",
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
) -> list[dict[str, Any]]:
    return meta_hierarchy.list_ad_accounts(environment, business_id)


@router.get("/pages")
def pages(
    environment: MetaEnvironment = "production",
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
) -> list[dict[str, Any]]:
    return meta_hierarchy.list_pages(environment, business_id)


@router.get("/campaigns")
def campaigns(
    environment: MetaEnvironment = "production",
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
) -> list[dict[str, Any]]:
    return meta_hierarchy.list_campaigns(environment, business_id, ad_account_id)


@router.get("/adsets")
def adsets(
    environment: MetaEnvironment = "production",
    campaign_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
) -> list[dict[str, Any]]:
    return meta_hierarchy.list_adsets(
        environment,
        campaign_id,
        ad_account_id,
        business_id,
    )


@router.get("/ads")
def ads(
    environment: MetaEnvironment = "production",
    adset_id: str | None = Query(default=None, min_length=1, max_length=128),
    campaign_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
) -> list[dict[str, Any]]:
    return meta_hierarchy.list_ads(
        environment,
        adset_id,
        campaign_id,
        ad_account_id,
        business_id,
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
) -> list[dict[str, Any]]:
    return meta_hierarchy.list_insights(
        environment,
        entity_level,
        entity_id,
        business_id,
        ad_account_id,
        date_start,
        date_stop,
    )


@router.get("/summary", response_model=list[MetaHierarchySummary])
def summary(
    environment: MetaEnvironment = "production",
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    entity_level: MetaEntityLevel = "campaign",
) -> list[dict[str, Any]]:
    return meta_hierarchy.get_hierarchy_summary(
        environment,
        business_id,
        entity_level,
    )


@router.post("/demo/seed", response_model=MetaDemoSeedResponse)
def seed_demo() -> MetaDemoSeedResponse:
    return MetaDemoSeedResponse(**meta_demo_seeder.seed_meta_demo_data())


@router.delete("/demo/reset", response_model=MetaDemoResetResponse)
def reset_demo() -> MetaDemoResetResponse:
    return MetaDemoResetResponse(**meta_demo_seeder.reset_meta_demo_data())


@router.post("/sync", response_model=MetaHierarchySyncResponse)
def sync_hierarchy(
    request: MetaHierarchySyncRequest,
) -> dict[str, Any]:
    return meta_hierarchy_sync.sync_meta_hierarchy(
        environment=request.environment,
        business_ids=request.business_ids,
        provider_id=request.provider_id,
        date_preset=request.date_preset,
        levels=request.levels,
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
) -> list[dict[str, Any]]:
    return meta_analytics.get_performance_breakdown(
        environment,
        entity_level,
        business_id,
        ad_account_id,
        date_start,
        date_stop,
    )


@router.get(
    "/analytics/diagnostics",
    response_model=MetaAnalyticsDiagnosticsResponse,
)
def diagnostics(
    environment: MetaEnvironment = "demo",
) -> dict[str, Any]:
    return meta_analytics.diagnose_hierarchy_data(environment)
