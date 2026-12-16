"""Authenticated read and demo-management endpoints for Meta hierarchy data."""

from typing import Any

from fastapi import APIRouter, Query

from backend.schemas.meta_hierarchy import (
    MetaDemoResetResponse,
    MetaDemoSeedResponse,
    MetaEnvironment,
    MetaEntityLevel,
    MetaHierarchySummary,
)
from backend.services import meta_demo_seeder, meta_hierarchy


router = APIRouter(prefix="/meta-hierarchy", tags=["Meta Hierarchy"])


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
