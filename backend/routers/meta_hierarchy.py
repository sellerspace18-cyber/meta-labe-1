"""Authenticated read and demo-management endpoints for Meta hierarchy data."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status

from backend.schemas.meta_hierarchy import (
    MetaBreakdownAnalyticsRow,
    MetaBreakdownExtractRequest,
    MetaBreakdownExtractionResponse,
    MetaBreakdownListResponse,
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
    MetaExtractRunDuplicate,
    MetaExtractRunRename,
    MetaSnapshotMetricsUpdate,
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
_DECIMAL_BREAKDOWN_FIELDS = (
    "spend", "ctr", "cpc", "cpm", "messages", "purchases",
    "cost_per_result", "frequency",
)
_TIME_WINDOWS = {"1H": None, "1D": 1, "7D": 7, "15D": 15, "20D": 20, "25D": 25, "30D": 30}


def _workspace_owner_id(
    owner_user_id: int | None = Query(default=None, ge=1),
    current_user: dict[str, Any] = Depends(require_auth),
) -> int:
    return resolve_workspace_owner_id(current_user, owner_user_id)


def _decimal_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, (Decimal, float, int)) and not isinstance(value, bool):
        decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
        return "0" if decimal_value.is_zero() else format(decimal_value.normalize(), "f")
    if isinstance(value, str):
        try:
            decimal_value = Decimal(value)
        except InvalidOperation:
            return value
        if decimal_value.is_finite():
            return "0" if decimal_value.is_zero() else format(decimal_value.normalize(), "f")
    return str(value)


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


def _view_snapshot(
    extract_run_id: str | None,
    owner_user_id: int,
    environment: str,
) -> dict[str, Any] | None:
    if extract_run_id == "all":
        return None
    run = None
    if extract_run_id in (None, "latest"):
        runs = meta_hierarchy_repo.list_extract_runs(
            owner_user_id,
            environment,
        )
        if runs:
            run = meta_hierarchy_repo.get_extract_run(
                str(runs[0]["id"]),
                owner_user_id,
            )
    else:
        run = meta_hierarchy_repo.get_extract_run(extract_run_id, owner_user_id)
        if run is None:
            raise HTTPException(status_code=404, detail="Extract run not found.")
    if run is not None and run.get("environment") != environment:
        raise HTTPException(status_code=404, detail="Extract run not found.")
    if run is None:
        return None
    snapshot = run.get("snapshot_json")
    return snapshot if isinstance(snapshot, dict) else {}


def _capture_extract_snapshot(
    environment: str,
    owner_user_id: int,
) -> dict[str, Any]:
    return {
        "tree": get_stored_meta_tree(
            environment,
            owner_user_id=owner_user_id,
        ),
        "insights": meta_hierarchy_repo.list_insights(
            environment,
            owner_user_id=owner_user_id,
        ),
        "breakdowns": meta_hierarchy_repo.list_insight_breakdowns(
            environment,
            owner_user_id=owner_user_id,
            limit=500,
        ),
    }


def _snapshot_tree(
    snapshot: dict[str, Any],
    business_id: str | None,
    ad_account_id: str | None,
) -> dict[str, Any]:
    tree = snapshot.get("tree")
    if not isinstance(tree, dict):
        return {"environment": "production", "businesses": [], "pages": []}
    result = dict(tree)
    businesses = [
        dict(business)
        for business in tree.get("businesses", [])
        if isinstance(business, dict)
        and (business_id is None or str(business.get("business_id")) == business_id)
    ]
    if ad_account_id is not None:
        for business in businesses:
            accounts = [
                dict(account)
                for account in business.get("ad_accounts", [])
                if isinstance(account, dict)
                and str(account.get("ad_account_id")) == ad_account_id
            ]
            for account in accounts:
                account["campaigns"] = [
                    dict(campaign) for campaign in account.get("campaigns", [])
                    if isinstance(campaign, dict)
                ]
            business["ad_accounts"] = accounts
    result["businesses"] = businesses
    if business_id is not None:
        result["pages"] = [
            page for page in tree.get("pages", [])
            if isinstance(page, dict)
            and str(page.get("business_id")) == business_id
        ]
    return result


def _time_window_rows(
    rows: list[dict[str, Any]],
    time_window: str | None,
    date_start: str | None = None,
    date_stop: str | None = None,
) -> list[dict[str, Any]]:
    normalized_window = time_window.upper() if time_window else None
    if normalized_window == "CUSTOM":
        if date_start is None or date_stop is None or date_start > date_stop:
            raise HTTPException(
                status_code=422,
                detail="Custom time windows require a valid date_start and date_stop.",
            )
        return [
            row for row in rows
            if isinstance(row, dict)
            and str(row.get("date_start") or "") >= date_start
            and str(row.get("date_stop") or "") <= date_stop
        ]
    if normalized_window is not None and normalized_window not in _TIME_WINDOWS:
        raise HTTPException(status_code=422, detail="Unsupported time window.")
    eligible = [
        row for row in rows
        if isinstance(row, dict)
        and (date_start is None or str(row.get("date_start") or "") >= date_start)
        and (date_stop is None or str(row.get("date_stop") or "") <= date_stop)
    ]
    if normalized_window is None:
        return eligible
    if normalized_window == "1H":
        eligible = [
            row for row in eligible
            if row.get("breakdown_group") == "hourly"
        ]
    dated = []
    for row in eligible:
        value = row.get("date_stop") or row.get("date_start")
        try:
            dated.append(date.fromisoformat(str(value)[:10]))
        except (TypeError, ValueError):
            continue
    if not dated:
        return []
    latest = max(dated)
    if normalized_window == "1H":
        return [
            row for row in eligible
            if row.get("date_start") is not None
            and row.get("date_stop") is not None
            and str(row["date_start"])[:10] <= latest.isoformat()
            and str(row["date_stop"])[:10] >= latest.isoformat()
        ]
    days = _TIME_WINDOWS[normalized_window]
    start = latest if days is None else latest - timedelta(days=days - 1)
    return [
        row for row in eligible
        if row.get("date_start") is not None
        and row.get("date_stop") is not None
        and str(row["date_start"])[:10] >= start.isoformat()
        and str(row["date_stop"])[:10] <= latest.isoformat()
    ]


def _hourly_performance(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[Any, ...], list[dict[str, Any]]] = {}
    for row in rows:
        key = (
            row.get("business_id"), row.get("ad_account_id"),
            row.get("entity_level"), row.get("entity_id"),
            row.get("currency"), row.get("date_start"), row.get("date_stop"),
        )
        grouped.setdefault(key, []).append(row)
    output = []
    for key, items in grouped.items():
        actions = [
            meta_analytics.extract_actions(
                item.get("actions_json"),
                item.get("cost_per_action_json"),
                item.get("spend"),
            )
            for item in items
        ]

        def metric_total(field: str) -> Decimal | None:
            values = [item.get(field) for item in items]
            if not values or any(value is None for value in values):
                return None
            return sum((Decimal(str(value)) for value in values), Decimal(0))

        action_totals = {}
        for field in (
            "messaging_conversations_started", "purchases", "link_clicks", "leads",
        ):
            values = [action.get(field) for action in actions]
            action_totals[field] = (
                sum((Decimal(str(value)) for value in values), Decimal(0))
                if values and all(value is not None for value in values) else None
            )
        spend = metric_total("spend")
        impressions = metric_total("impressions")
        clicks = metric_total("clicks")
        messages = action_totals["messaging_conversations_started"]
        purchases = action_totals["purchases"]
        results = sum(
            (value for value in (messages, purchases) if value is not None),
            Decimal(0),
        )
        output.append({
            "business_id": key[0], "ad_account_id": key[1],
            "entity_level": key[2], "entity_id": key[3], "currency": key[4],
            "date_start": key[5], "date_stop": key[6],
            "spend": float(spend) if spend is not None else None,
            "impressions": float(impressions) if impressions is not None else None,
            "reach": items[0].get("reach") if len(items) == 1 else None,
            "clicks": float(clicks) if clicks is not None else None,
            "messaging_conversations_started": (
                float(messages) if messages is not None else None
            ),
            "purchases": float(purchases) if purchases is not None else None,
            "link_clicks": action_totals["link_clicks"],
            "leads": action_totals["leads"],
            "cost_per_message": (
                float(spend / messages)
                if spend is not None and messages is not None and messages > 0 else None
            ),
            "cost_per_purchase": (
                float(spend / purchases)
                if spend is not None and purchases is not None and purchases > 0 else None
            ),
            "ctr": (
                float(clicks / impressions * 100)
                if clicks is not None and impressions else None
            ),
            "cpc": (
                float(spend / clicks)
                if spend is not None and clicks else None
            ),
            "cpm": (
                float(spend / impressions * 1000)
                if spend is not None and impressions else None
            ),
            "cost_per_result": (
                float(spend / results)
                if spend is not None and results > 0 else None
            ),
        })
    return output


_COMPARISON_ACTIONS = {
    "messages": (
        "onsite_conversion.messaging_conversation_started_7d",
        "onsite_conversion.total_messaging_connection",
    ),
    "purchases": ("purchase", "offsite_conversion.fb_pixel_purchase", "omni_purchase"),
}
_COMPARISON_SUM_FIELDS = ("spend", "impressions", "clicks")


def _exact_action_total(row: dict[str, Any], aliases: tuple[str, ...]) -> Decimal | None:
    value = row.get("actions_json")
    if value is None:
        return None
    actions = json.loads(value) if isinstance(value, str) else value
    if not isinstance(actions, list):
        return None
    values: dict[str, Decimal] = {}
    for action in actions:
        if not isinstance(action, dict) or action.get("action_type") is None:
            continue
        try:
            number = Decimal(str(action.get("value")))
        except (InvalidOperation, TypeError, ValueError):
            continue
        if number.is_finite():
            values.setdefault(str(action["action_type"]), number)
    return next(
        (values[name] for name in aliases if name in values),
        Decimal(0),
    )


def _comparison_metrics(rows: list[dict[str, Any]]) -> dict[str, Decimal | None]:
    totals: dict[str, Decimal | None] = {}
    for field in _COMPARISON_SUM_FIELDS:
        values = [row.get(field) for row in rows]
        totals[field] = (
            sum((Decimal(str(value)) for value in values), Decimal(0))
            if values and all(value is not None for value in values)
            else None
        )
    totals["reach"] = (
        Decimal(str(rows[0]["reach"]))
        if len(rows) == 1 and rows[0].get("reach") is not None
        else None
    )
    for field, aliases in _COMPARISON_ACTIONS.items():
        values = [_exact_action_total(row, aliases) for row in rows]
        totals[field] = (
            sum((value for value in values if value is not None), Decimal(0))
            if values and all(value is not None for value in values)
            else None
        )
    results = [
        totals[field] for field in ("messages", "purchases")
        if totals[field] is not None
    ]
    result_count = sum(results, Decimal(0))
    spend = totals["spend"]
    impressions = totals["impressions"]
    clicks = totals["clicks"]
    totals["ctr"] = (
        clicks * Decimal(100) / impressions
        if clicks is not None and impressions not in (None, Decimal(0))
        else None
    )
    totals["cpc"] = (
        spend / clicks if spend is not None and clicks not in (None, Decimal(0))
        else None
    )
    totals["cpm"] = (
        spend * Decimal(1000) / impressions
        if spend is not None and impressions not in (None, Decimal(0))
        else None
    )
    totals["cost_per_result"] = (
        spend / result_count if spend is not None and result_count > 0 else None
    )
    return totals


def _decimal_delta(base: Decimal | None, target: Decimal | None) -> str | None:
    return _decimal_text(target - base) if base is not None and target is not None else None


def _compare_snapshots(
    base_run: dict[str, Any],
    target_run: dict[str, Any],
) -> dict[str, Any]:
    base_snapshot = base_run.get("snapshot_json")
    target_snapshot = target_run.get("snapshot_json")
    base_insights = base_snapshot.get("insights", []) if isinstance(base_snapshot, dict) else []
    target_insights = target_snapshot.get("insights", []) if isinstance(target_snapshot, dict) else []

    def grouped(rows: Any) -> dict[tuple[str, str, str, str], list[dict[str, Any]]]:
        result: dict[tuple[str, str, str, str], list[dict[str, Any]]] = {}
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict):
                continue
            key = (
                str(row.get("entity_level") or ""),
                str(row.get("entity_id") or ""),
                str(row.get("ad_account_id") or ""),
                str(row.get("currency") or ""),
            )
            result.setdefault(key, []).append(row)
        return result

    base_entities = grouped(base_insights)
    target_entities = grouped(target_insights)
    all_keys = sorted(set(base_entities) | set(target_entities))
    entity_values = []
    for key in all_keys:
        base_metrics = _comparison_metrics(base_entities.get(key, []))
        target_metrics = _comparison_metrics(target_entities.get(key, []))
        delta = {
            metric: _decimal_delta(base_metrics[metric], target_metrics[metric])
            for metric in base_metrics
        }
        entity_values.append({
            "entity_level": key[0],
            "entity_id": key[1],
            "ad_account_id": key[2],
            "currency": key[3] or None,
            "base": {field: _decimal_text(value) for field, value in base_metrics.items()},
            "target": {field: _decimal_text(value) for field, value in target_metrics.items()},
            "delta": delta,
        })

    def selected_level(run: dict[str, Any], rows: list[dict[str, Any]]) -> str | None:
        node_type = str(run.get("node_type") or "")
        level = {"ad_account": "account"}.get(node_type, node_type)
        if level in meta_hierarchy_repo.ENTITY_LEVELS:
            return level
        target_id = run.get("target_id")
        if target_id is not None:
            matching = next(
                (str(row.get("entity_level")) for row in rows
                 if str(row.get("entity_id")) == str(target_id)),
                None,
            )
            if matching:
                return matching
        levels = {str(row.get("entity_level")) for row in rows}
        return next((candidate for candidate in ("campaign", "adset", "ad", "account") if candidate in levels), None)

    base_level = selected_level(base_run, base_insights)
    target_level = selected_level(target_run, target_insights)
    selected = base_level if base_level == target_level else None
    if selected is None:
        selected = base_level or target_level
    base_summary_rows = [
        row for row in base_insights
        if isinstance(row, dict) and (selected is None or row.get("entity_level") == selected)
    ]
    target_summary_rows = [
        row for row in target_insights
        if isinstance(row, dict) and (selected is None or row.get("entity_level") == selected)
    ]
    base_summary = _comparison_metrics(base_summary_rows)
    target_summary = _comparison_metrics(target_summary_rows)
    return {
        "base_run_id": base_run["id"],
        "target_run_id": target_run["id"],
        "summary_entity_level": selected,
        "summary": {
            "base": {field: _decimal_text(value) for field, value in base_summary.items()},
            "target": {field: _decimal_text(value) for field, value in target_summary.items()},
            "delta": {
                field: _decimal_delta(base_summary[field], target_summary[field])
                for field in base_summary
            },
        },
        "entities": entity_values,
    }


def _snapshot_label(
    node_type: str,
    target_id: str | None,
    date_preset: str,
    environment: str,
    owner_user_id: int,
    entity_level: str | None = None,
) -> str:
    scope = node_type.replace("_", " ").title()
    lookup = {
        "business": (meta_hierarchy_repo.list_businesses, "business_id"),
        "ad_account": (meta_hierarchy_repo.list_ad_accounts, "ad_account_id"),
        "account": (meta_hierarchy_repo.list_ad_accounts, "ad_account_id"),
        "page": (meta_hierarchy_repo.list_pages, "page_id"),
        "campaign": (meta_hierarchy_repo.list_campaigns, "campaign_id"),
        "adset": (meta_hierarchy_repo.list_adsets, "adset_id"),
        "ad": (meta_hierarchy_repo.list_ads, "ad_id"),
    }
    key = entity_level or node_type
    if target_id is not None:
        source = lookup.get(key)
        if source is not None:
            records = source[0](environment, owner_user_id=owner_user_id)
            match = next(
                (row for row in records if str(row.get(source[1])) == target_id),
                None,
            )
            if match:
                scope = str(match.get("name") or target_id)
        else:
            scope = target_id
    window = date_preset.lower().replace("last_", "").replace("d", "D")
    if window == "maximum":
        window = "Max"
    if not window:
        window = date_preset
    timestamp = datetime.now().astimezone().strftime("%d %b %H:%M")
    return f"{scope} · {window} · {timestamp}"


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
    node_type: str,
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
    label = request.label.strip() if request.label else _snapshot_label(
        request.node_type,
        str(request.target_id) if request.target_id is not None else None,
        request.date_preset,
        request.environment,
        workspace_owner_id,
    )
    if not label:
        raise HTTPException(status_code=422, detail="Snapshot name must not be empty.")
    extract_run_id = meta_hierarchy_repo.create_extract_run(
        workspace_owner_id,
        request.environment,
        request.provider_id,
        request.node_type,
        str(request.target_id) if request.target_id is not None else None,
        label=label,
    )
    token = meta_hierarchy_repo.begin_extract_run_context(extract_run_id)
    try:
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
    except Exception:
        meta_hierarchy_repo.end_extract_run_context(token)
        meta_hierarchy_repo.finish_extract_run(
            extract_run_id,
            workspace_owner_id,
            "failed",
            {"errors": 1},
        )
        raise
    else:
        meta_hierarchy_repo.end_extract_run_context(token)
    extracted_at = datetime.now(timezone.utc)
    try:
        snapshot = _capture_extract_snapshot(request.environment, workspace_owner_id)
        meta_hierarchy_repo.finish_extract_run(
            extract_run_id,
            workspace_owner_id,
            result["status"],
            result["counts"],
            snapshot,
        )
    except Exception:
        meta_hierarchy_repo.finish_extract_run(
            extract_run_id,
            workspace_owner_id,
            "failed",
            {"errors": 1},
        )
        raise
    return {
        "status": result["status"],
        "counts": result["counts"],
        "data": result["extracted_node"],
        "extracted_node": result["extracted_node"],
        "errors": result["errors"],
        "extract_run_id": extract_run_id,
        "extracted_at": extracted_at,
    }


@router.get("/tree")
def stored_tree(
    environment: MetaEnvironment = "production",
    extract_run_id: str | None = Query(default=None, max_length=36),
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    snapshot = _view_snapshot(extract_run_id, workspace_owner_id, environment)
    if snapshot is not None:
        result = _snapshot_tree(snapshot, business_id, ad_account_id)
        result["environment"] = environment
        return result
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
    extract_run_id: str | None = Query(default=None, max_length=36),
    entity_level: MetaEntityLevel | None = None,
    entity_id: str | None = Query(default=None, min_length=1, max_length=128),
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    date_start: str | None = Query(default=None, min_length=10, max_length=10),
    date_stop: str | None = Query(default=None, min_length=10, max_length=10),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    snapshot = _view_snapshot(extract_run_id, workspace_owner_id, environment)
    if snapshot is not None:
        rows = snapshot.get("insights", [])
        return [
            row for row in rows
            if isinstance(row, dict)
            and row.get("environment", environment) == environment
            and (entity_level is None or row.get("entity_level") == entity_level)
            and (entity_id is None or row.get("entity_id") == entity_id)
            and (business_id is None or row.get("business_id") == business_id)
            and (ad_account_id is None or row.get("ad_account_id") == ad_account_id)
            and (date_start is None or str(row.get("date_start")) >= date_start)
            and (date_stop is None or str(row.get("date_stop")) <= date_stop)
        ]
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


@router.get("/breakdowns", response_model=MetaBreakdownListResponse)
def breakdowns(
    environment: MetaEnvironment = "production",
    extract_run_id: str | None = Query(default=None, max_length=36),
    breakdown_group: MetaBreakdownGroup | None = None,
    entity_level: MetaEntityLevel | None = None,
    entity_id: str | None = Query(default=None, min_length=1, max_length=128),
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    date_start: str | None = Query(default=None, min_length=10, max_length=10),
    date_stop: str | None = Query(default=None, min_length=10, max_length=10),
    time_window: str | None = Query(default=None, max_length=6),
    limit: int = Query(default=500, ge=1, le=500),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    snapshot = _view_snapshot(extract_run_id, workspace_owner_id, environment)
    selected_group = "hourly" if time_window and time_window.lower() == "1h" else breakdown_group
    if snapshot is None:
        rows = meta_hierarchy.list_insight_breakdowns(
            environment,
            breakdown_group=selected_group,
            entity_level=entity_level,
            entity_id=entity_id,
            business_id=business_id,
            ad_account_id=ad_account_id,
            date_start=date_start,
            date_stop=date_stop,
            limit=limit,
            owner_user_id=workspace_owner_id,
        )
    else:
        rows = [
            row for row in snapshot.get("breakdowns", [])
            if isinstance(row, dict)
            and row.get("environment", environment) == environment
            and (selected_group is None or row.get("breakdown_group") == selected_group)
            and (entity_level is None or row.get("entity_level") == entity_level)
            and (entity_id is None or row.get("entity_id") == entity_id)
            and (business_id is None or row.get("business_id") == business_id)
            and (ad_account_id is None or row.get("ad_account_id") == ad_account_id)
            and (date_start is None or str(row.get("date_start")) >= date_start)
            and (date_stop is None or str(row.get("date_stop")) <= date_stop)
        ]
    filtered_rows = _time_window_rows(rows, time_window, date_start, date_stop)
    limited_rows = filtered_rows[:limit]
    stored_total = meta_hierarchy_repo.count_insight_breakdowns(
        environment,
        owner_user_id=workspace_owner_id,
    )
    stored_for_group = meta_hierarchy_repo.count_insight_breakdowns(
        environment,
        breakdown_group=selected_group,
        owner_user_id=workspace_owner_id,
    )
    return {
        "rows": [
            {
                **row,
                **{
                    field: _decimal_text(row.get(field))
                    for field in _DECIMAL_BREAKDOWN_FIELDS
                },
            }
            for row in limited_rows
        ],
        "stored_total_for_owner": stored_total,
        "stored_for_group": stored_for_group,
        "filtered_count": len(filtered_rows),
    }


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
    environment: MetaEnvironment = "production",
    extract_run_id: str | None = Query(default=None, max_length=36),
    entity_level: MetaEntityLevel = "campaign",
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    date_start: str | None = Query(default=None, min_length=10, max_length=10),
    date_stop: str | None = Query(default=None, min_length=10, max_length=10),
    time_window: str | None = Query(default=None, max_length=6),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    snapshot = _view_snapshot(extract_run_id, workspace_owner_id, environment)
    if time_window and time_window.lower() == "1h":
        hourly = (
            snapshot.get("breakdowns", [])
            if snapshot is not None
            else meta_hierarchy.list_insight_breakdowns(
                environment,
                breakdown_group="hourly",
                business_id=business_id,
                ad_account_id=ad_account_id,
                owner_user_id=workspace_owner_id,
            )
        )
        selected_hourly = [
            row for row in _time_window_rows(
                hourly,
                time_window,
                date_start,
                date_stop,
            )
            if row.get("entity_level") == entity_level
            and (business_id is None or row.get("business_id") == business_id)
            and (ad_account_id is None or row.get("ad_account_id") == ad_account_id)
        ]
        return _hourly_performance(selected_hourly)
    insight_rows = (
        snapshot.get("insights", [])
        if snapshot is not None
        else meta_hierarchy.list_insights(
            environment,
            entity_level=entity_level,
            business_id=business_id,
            ad_account_id=ad_account_id,
            owner_user_id=workspace_owner_id,
        )
    )
    insight_rows = _time_window_rows(
        insight_rows,
        time_window,
        date_start,
        date_stop,
    )
    return meta_analytics.get_performance_breakdown(
        environment,
        entity_level,
        business_id,
        ad_account_id,
        None,
        None,
        workspace_owner_id,
        source_rows=insight_rows,
    )


@router.get(
    "/analytics/breakdowns",
    response_model=list[MetaBreakdownAnalyticsRow],
)
def breakdown_analytics(
    environment: MetaEnvironment = "production",
    extract_run_id: str | None = Query(default=None, max_length=36),
    breakdown_group: MetaBreakdownGroup = Query(...),
    entity_level: MetaEntityLevel = "campaign",
    entity_id: str | None = Query(default=None, min_length=1, max_length=128),
    business_id: str | None = Query(default=None, min_length=1, max_length=128),
    ad_account_id: str | None = Query(default=None, min_length=1, max_length=128),
    date_start: str | None = Query(default=None, min_length=10, max_length=10),
    date_stop: str | None = Query(default=None, min_length=10, max_length=10),
    time_window: str | None = Query(default=None, max_length=6),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    snapshot = _view_snapshot(extract_run_id, workspace_owner_id, environment)
    selected_group = "hourly" if time_window and time_window.lower() == "1h" else breakdown_group
    source_rows = (
        snapshot.get("breakdowns", [])
        if snapshot is not None
        else meta_hierarchy.list_insight_breakdowns(
            environment,
            breakdown_group=selected_group,
            entity_level=entity_level,
            entity_id=entity_id,
            business_id=business_id,
            ad_account_id=ad_account_id,
            owner_user_id=workspace_owner_id,
        )
    )
    source_rows = _time_window_rows(
        source_rows,
        time_window,
        date_start,
        date_stop,
    )
    rows = meta_analytics.get_breakdown_summary(
        environment,
        selected_group,
        entity_level,
        entity_id,
        business_id,
        ad_account_id,
        workspace_owner_id,
        source_rows=source_rows,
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
    target_id = request.entity_id or request.ad_account_id
    label = request.label.strip() if request.label else _snapshot_label(
        "breakdowns",
        target_id,
        request.date_preset,
        request.environment,
        workspace_owner_id,
        request.entity_level,
    )
    if not label:
        raise HTTPException(status_code=422, detail="Snapshot name must not be empty.")
    selected_provider_id = request.provider_id
    if selected_provider_id is None and request.extract_run_id:
        selected_run = meta_hierarchy_repo.get_extract_run(
            request.extract_run_id,
            workspace_owner_id,
        )
        if selected_run:
            selected_provider_id = (
                int(selected_run["provider_id"])
                if selected_run.get("provider_id") is not None
                else None
            )
    if selected_provider_id is None:
        latest_runs = meta_hierarchy_repo.list_extract_runs(
            workspace_owner_id,
            request.environment,
        )
        for latest_run in latest_runs:
            if latest_run.get("provider_id") is not None:
                selected_provider_id = int(latest_run["provider_id"])
                break
    extract_run_id = meta_hierarchy_repo.create_extract_run(
        workspace_owner_id,
        request.environment,
        selected_provider_id,
        "breakdowns",
        target_id,
        label=label,
    )
    token = meta_hierarchy_repo.begin_extract_run_context(extract_run_id)
    try:
        result = meta_hierarchy_sync.extract_meta_breakdowns(
            environment=request.environment,
            ad_account_id=request.ad_account_id,
            entity_id=request.entity_id,
            entity_level=request.entity_level,
            breakdown_groups=request.breakdown_groups,
            provider_id=selected_provider_id,
            date_preset=request.date_preset,
            since=request.since.isoformat() if request.since else None,
            until=request.until.isoformat() if request.until else None,
            owner_user_id=workspace_owner_id,
        )
    except Exception:
        meta_hierarchy_repo.end_extract_run_context(token)
        meta_hierarchy_repo.finish_extract_run(
            extract_run_id,
            workspace_owner_id,
            "failed",
            {"errors": 1},
        )
        raise
    else:
        meta_hierarchy_repo.end_extract_run_context(token)
    extracted_at = datetime.now(timezone.utc)
    try:
        snapshot = _capture_extract_snapshot(request.environment, workspace_owner_id)
        meta_hierarchy_repo.finish_extract_run(
            extract_run_id,
            workspace_owner_id,
            result["status"],
            result["counts"],
            snapshot,
        )
    except Exception:
        meta_hierarchy_repo.finish_extract_run(
            extract_run_id,
            workspace_owner_id,
            "failed",
            {"errors": 1},
        )
        raise
    return {
        **result,
        "extract_run_id": extract_run_id,
        "extracted_at": extracted_at,
    }


@router.get("/extract-runs")
def extract_runs(
    environment: MetaEnvironment = "production",
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> list[dict[str, Any]]:
    return meta_hierarchy_repo.list_extract_runs(
        workspace_owner_id,
        environment,
    )


@router.post("/extract-runs/{run_id}/duplicate", status_code=status.HTTP_201_CREATED)
def duplicate_extract_run(
    run_id: str = Path(..., min_length=1, max_length=36),
    workspace_owner_id: int = Depends(_workspace_owner_id),
    current_user: dict[str, Any] = Depends(require_auth),
    request: MetaExtractRunDuplicate | None = None,
) -> dict[str, Any]:
    source_label = next(
        (
            item.get("label", run_id)
            for item in meta_hierarchy_repo.list_extract_runs(workspace_owner_id)
            if item.get("id") == run_id
        ),
        run_id,
    )
    requested_label = request.label.strip() if request and request.label else None
    try:
        run = meta_hierarchy.duplicate_extract_run(
            run_id,
            workspace_owner_id,
            current_user,
            requested_label,
        )
    except meta_hierarchy_repo.MetaHierarchyNodeNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    return {
        "extract_run_id": run["id"],
        "is_local_copy": True,
        "source_run_id": run["source_run_id"],
        "label": run.get("label") or f"{source_label} (Local Copy)",
    }


@router.patch("/extract-runs/{run_id}")
def rename_extract_run(
    request: MetaExtractRunRename,
    run_id: str = Path(..., min_length=1, max_length=36),
    workspace_owner_id: int = Depends(_workspace_owner_id),
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    allow_real = (
        str(current_user.get("username", "")).lower() == "bibich"
        and str(current_user.get("role", "")).upper() == "ADMIN"
    )
    try:
        run = meta_hierarchy.rename_extract_run(
            run_id,
            workspace_owner_id,
            current_user,
            request.label,
            allow_real_snapshot=allow_real,
        )
    except meta_hierarchy_repo.MetaHierarchyNodeNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    return {
        "id": run["id"],
        "label": run["label"],
        "is_local_copy": bool(run.get("is_local_copy")),
    }


@router.get("/extract-runs/compare")
def compare_extract_runs(
    base_run_id: str = Query(..., min_length=1, max_length=36),
    target_run_id: str = Query(..., min_length=1, max_length=36),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    base_run = meta_hierarchy_repo.get_extract_run(base_run_id, workspace_owner_id)
    target_run = meta_hierarchy_repo.get_extract_run(target_run_id, workspace_owner_id)
    if base_run is None or target_run is None:
        raise HTTPException(status_code=404, detail="Extract run not found.")
    if base_run.get("environment") != target_run.get("environment"):
        raise HTTPException(
            status_code=422,
            detail="Snapshots must use the same Meta environment to compare.",
        )
    return _compare_snapshots(base_run, target_run)


@router.delete("/extract-runs/{run_id}")
def delete_extract_run(
    run_id: str = Path(..., min_length=1, max_length=36),
    allow_real_snapshot: bool = Query(default=False),
    workspace_owner_id: int = Depends(_workspace_owner_id),
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    allow_real = (
        allow_real_snapshot
        and str(current_user.get("username", "")).lower() == "bibich"
        and str(current_user.get("role", "")).upper() == "ADMIN"
    )
    try:
        meta_hierarchy.delete_extract_run(
            run_id,
            workspace_owner_id,
            current_user,
            allow_real_snapshot=allow_real,
        )
    except meta_hierarchy_repo.MetaHierarchyNodeNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=403, detail=str(error)) from error
    return {"deleted": True, "extract_run_id": run_id}


@router.patch("/metrics/{entity_level}/{entity_id}")
def update_snapshot_metrics(
    entity_level: MetaEntityLevel,
    entity_id: str = Path(..., min_length=1, max_length=128),
    request: MetaSnapshotMetricsUpdate = ...,
    workspace_owner_id: int = Depends(_workspace_owner_id),
    current_user: dict[str, Any] = Depends(require_auth),
) -> dict[str, Any]:
    try:
        updated = meta_hierarchy.update_snapshot_metrics(
            entity_level,
            entity_id,
            workspace_owner_id,
            current_user,
            request.extract_run_id,
            request.model_dump(exclude={"extract_run_id"}, exclude_unset=True),
        )
    except meta_hierarchy_repo.MetaHierarchyNodeNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    return {"storage": "local_mysql", **updated}


@router.get(
    "/analytics/diagnostics",
    response_model=MetaAnalyticsDiagnosticsResponse,
)
def diagnostics(
    environment: MetaEnvironment = "production",
    extract_run_id: str | None = Query(default=None, max_length=36),
    workspace_owner_id: int = Depends(_workspace_owner_id),
) -> dict[str, Any]:
    snapshot = _view_snapshot(extract_run_id, workspace_owner_id, environment)
    return meta_analytics.diagnose_hierarchy_data(
        environment,
        workspace_owner_id,
        source_rows=(
            snapshot.get("insights", [])
            if snapshot is not None else None
        ),
    )
