"""Apply privacy and spend rules around AI provider requests."""

from datetime import datetime, timezone
from typing import Any

import config
from ai.analyst import build_analysis_prompt
from ai.client import AIClientError, AIResult, generate, maximum_estimated_cost
from ai.providers.registry import DEFAULT_MODELS
from data.repo import MySQLError, get_ai_usage, log_ai_usage
from services.reporting import report_bundle


def analyze_ads(date_preset: str, account_id: str | None = None) -> dict[str, Any]:
    bundle = report_bundle(date_preset, account_id)
    month_key = datetime.now(timezone.utc).strftime("%Y-%m")
    try:
        used_usd = get_ai_usage(month_key)
    except MySQLError as exc:
        raise AIClientError("Could not verify the AI monthly spend cap.") from exc
    if used_usd >= config.AI_MONTHLY_CAP_USD:
        model = config.AI_MODEL or DEFAULT_MODELS.get(config.AI_PROVIDER, "unknown")
        _log_ai_usage(config.AI_PROVIDER, model, 0, 0, 0.0, "blocked")
        raise AIClientError("The AI monthly spend cap has been reached.")

    prompt = build_analysis_prompt(bundle["summary"], bundle["alerts"])
    model = config.AI_MODEL or DEFAULT_MODELS.get(config.AI_PROVIDER, "unknown")
    cost_ceiling = maximum_estimated_cost(config.AI_PROVIDER, len(prompt))
    if used_usd + cost_ceiling > config.AI_MONTHLY_CAP_USD:
        _log_ai_usage(config.AI_PROVIDER, model, 0, 0, 0.0, "blocked")
        raise AIClientError("The remaining monthly budget is too small for a safe AI request.")

    try:
        result: AIResult = generate(prompt, aggregate_only=True)
    except AIClientError:
        _log_ai_usage("unknown", "unknown", 0, 0, 0.0, "failed")
        raise

    if used_usd + result.estimated_cost_usd > config.AI_MONTHLY_CAP_USD:
        _log_ai_usage(
            result.provider,
            result.model,
            result.prompt_tokens,
            result.completion_tokens,
            result.estimated_cost_usd,
            "cap_exceeded",
        )
        raise AIClientError("The AI request exceeded the remaining monthly spend cap.")
    _log_ai_usage(
        result.provider,
        result.model,
        result.prompt_tokens,
        result.completion_tokens,
        result.estimated_cost_usd,
        "success",
    )
    return {
        "analysis": result.text,
        "provider": result.provider,
        "model": result.model,
        "estimated_cost_usd": result.estimated_cost_usd,
        "date_preset": date_preset,
    }


def _log_ai_usage(
    provider: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    cost: float,
    status: str,
) -> None:
    try:
        log_ai_usage(provider, model, "report_analysis", prompt_tokens, completion_tokens, cost, status)
    except MySQLError as exc:
        raise AIClientError("AI usage could not be recorded.") from exc
