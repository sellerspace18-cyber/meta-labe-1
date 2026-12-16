"""Read-only AI Agent summaries built from MySQL ads data."""

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from typing import Any

import config
from database.providers_repo import get_provider_runtime_config
from backend.schemas import AIAgentChatResponse
from backend.services.providers_registry import record_provider_api_error
from backend.services.reporting import DATE_PRESETS, load_ads_data
from database.repo import get_accounts
from database import ai_messages_repo
from providers.deepseek.client import (
    DeepSeekProviderError,
    send_chat_completion,
)
from backend.services.gateway import execute_external_call


def _number(value: Any) -> float:
    if value is None:
        return 0.0
    try:
        return float(value)
    except (TypeError, ValueError, InvalidOperation):
        return 0.0


def _decimal(value: Any) -> Decimal:
    try:
        return Decimal(str(value or 0))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal("0")


def _aggregate(rows: list[dict[str, Any]]) -> dict[str, float]:
    spend = sum((_decimal(row.get("spend")) for row in rows), Decimal("0"))
    impressions = sum(int(_number(row.get("impressions"))) for row in rows)
    clicks = sum(int(_number(row.get("clicks"))) for row in rows)
    ctr = (Decimal(clicks) / Decimal(impressions) * Decimal("100")) if impressions else Decimal("0")
    return {
        "spend": float(spend),
        "impressions": impressions,
        "clicks": clicks,
        "ctr": float(ctr),
    }


def _top(rows: list[dict[str, Any]], name_key: str, id_key: str, limit: int = 3) -> list[dict[str, Any]]:
    ranked = sorted(rows, key=lambda row: _decimal(row.get("spend")), reverse=True)
    return [
        {
            "name": str(row.get(name_key) or row.get(id_key) or "Unnamed"),
            "spend": round(_number(row.get("spend")), 2),
            "impressions": int(_number(row.get("impressions"))),
            "clicks": int(_number(row.get("clicks"))),
            "ctr": round(_number(row.get("ctr")), 4),
        }
        for row in ranked[:limit]
    ]


def _account_statuses(accounts: list[dict[str, Any]], account_id: str | None) -> list[dict[str, Any]]:
    rows = accounts
    if account_id and account_id != "ALL":
        rows = [row for row in rows if str(row.get("account_id")) == account_id]
    return [
        {
            "account_id": str(row.get("account_id") or ""),
            "name": str(row.get("name") or ""),
            "enabled": str(row.get("enabled")).lower() in {"1", "true", "yes"},
        }
        for row in rows
    ]


def _summary(
    message: str,
    account_id: str | None,
    accounts: list[dict[str, Any]],
    campaigns: list[dict[str, Any]],
    ads: list[dict[str, Any]],
) -> str:
    totals = _aggregate(campaigns)
    ad_totals = _aggregate(ads)
    status_rows = _account_statuses(accounts, account_id)
    if account_id and account_id != "ALL" and not status_rows:
        return (
            f"No MySQL account record was found for account_id '{account_id}'. "
            "No ad or insight totals are available for that filter."
        )
    if not campaigns and not ads:
        scope = "the selected account" if account_id and account_id != "ALL" else "active accounts"
        return f"No synced campaign or ad data is currently available in MySQL for {scope}."

    question = message.lower()
    lines = [
        "MySQL summary:",
        f"- Campaign totals: spend ${totals['spend']:,.2f}, "
        f"{totals['impressions']:,.0f} impressions, {totals['clicks']:,.0f} clicks, "
        f"CTR {totals['ctr']:,.4f}%."
    ]
    if "status" in question or "account" in question:
        if status_rows:
            status_text = ", ".join(
                f"{row['name'] or row['account_id']}={'enabled' if row['enabled'] else 'disabled'}"
                for row in status_rows
            )
            lines.append(f"- Account status: {status_text}.")
    if "ad" in question or "top" in question or "campaign" in question:
        top_campaigns = _top(campaigns, "name", "campaign_id")
        if top_campaigns:
            names = ", ".join(
                f"{row['name']} (${row['spend']:,.2f})"
                for row in top_campaigns
            )
            lines.append(f"- Top campaigns by spend: {names}.")
        top_ads = _top(ads, "name", "ad_id")
        if top_ads:
            names = ", ".join(
                f"{row['name']} (${row['spend']:,.2f})"
                for row in top_ads
            )
            lines.append(f"- Top ads by spend: {names}.")
    if "impression" in question or "click" in question or "ctr" in question:
        lines.append(
            f"- Ad totals: spend ${ad_totals['spend']:,.2f}, "
            f"{ad_totals['impressions']:,.0f} impressions, "
            f"{ad_totals['clicks']:,.0f} clicks, CTR {ad_totals['ctr']:,.4f}%."
        )
    return "\n".join(lines)


def chat(message: str, account_id: str | None = None) -> AIAgentChatResponse:
    registry = get_provider_runtime_config("deepseek-ai")
    if (
        registry
        and registry.get("enabled") is True
        and registry.get("status") != "DISABLED"
    ):
        model = str(
            registry.get("DEEPSEEK_MODEL")
            or registry.get("model_name")
            or "deepseek-flash"
        ).strip() or "deepseek-flash"
        user_row = ai_messages_repo.create_message(
            "deepseek-ai",
            model,
            "user",
            message,
            status="SENT",
        )
        try:
            completion = execute_external_call(
                "deepseek",
                "chat_completion",
                lambda: send_chat_completion(
                    [{"role": "user", "content": message}],
                    model=model,
                ),
                account_or_session=account_id,
            )
        except DeepSeekProviderError as error:
            record_provider_api_error(
                "deepseek-ai",
                error,
                source_layer="backend.services.ai_agent",
                var_key="DEEPSEEK_API_KEY",
            )
            ai_messages_repo.create_message(
                "deepseek-ai",
                model,
                "assistant",
                "",
                status="FAILED",
                error_detail=str(error),
            )
            raise

        reply = str(completion.get("reply") if isinstance(completion, dict) else completion)
        resolved_model = str(
            completion.get("model")
            if isinstance(completion, dict) and completion.get("model")
            else model
        )
        assistant_row = ai_messages_repo.create_message(
            "deepseek-ai",
            resolved_model,
            "assistant",
            reply,
            status="RECEIVED",
        )
        return AIAgentChatResponse(
            reply=reply,
            mode="deepseek",
            account_id=account_id,
            metrics_used={},
            model=resolved_model,
            user_message_id=int(user_row["id"]),
            assistant_message_id=int(assistant_row["id"]),
            timestamp=datetime.now(timezone.utc),
        )

    config.reload_config()
    accounts = get_accounts(enabled=None)
    date_preset = getattr(config, "DEFAULT_DATE_PRESET", "last_7d")
    if date_preset not in DATE_PRESETS:
        date_preset = "last_7d"
    ads_data = load_ads_data(
        date_preset=date_preset,
        account_id=account_id,
    )
    campaigns = ads_data["campaigns"]
    ads = ads_data["ads"]
    status_rows = _account_statuses(accounts, account_id)
    totals = _aggregate(campaigns)
    ad_totals = _aggregate(ads)

    reply = _summary(message, account_id, accounts, campaigns, ads)
    external_llm = False
    for slug in ("ai-provider", "deepseek-ai"):
        registry = get_provider_runtime_config(slug)
        if not registry:
            continue
        registry_provider = str(
            registry.get("AI_PROVIDER") or ("deepseek" if slug == "deepseek-ai" else "")
        ).strip().lower()
        registry_key = {
            "claude": "ANTHROPIC_API_KEY",
            "anthropic": "ANTHROPIC_API_KEY",
            "gemini": "GEMINI_API_KEY",
            "openai": "OPENAI_API_KEY",
            "deepseek": "DEEPSEEK_API_KEY",
        }.get(registry_provider, "")
        api_key = str(
            registry.get(registry_key)
            or registry.get("GEMINI_API_KEY")
            or registry.get("OPENAI_API_KEY")
            or registry.get("ANTHROPIC_API_KEY")
            or registry.get("DEEPSEEK_API_KEY")
            or ""
        )
        if api_key:
            external_llm = True
            break
    metrics_used = {
        "accounts": status_rows,
        "campaign_totals": totals,
        "ad_totals": ad_totals,
        "top_campaigns": _top(campaigns, "name", "campaign_id"),
        "top_ads": _top(ads, "name", "ad_id"),
        "external_llm_configured": external_llm,
    }
    if not external_llm:
        metrics_used["external_llm_error"] = {
            "error_code": "CONFIG_ERR",
            "message": "No enabled AI provider with an active API key is configured in MySQL.",
        }
    return AIAgentChatResponse(
        reply=reply,
        mode="mysql_summary",
        account_id=account_id,
        metrics_used=metrics_used,
        timestamp=datetime.now(timezone.utc),
    )
