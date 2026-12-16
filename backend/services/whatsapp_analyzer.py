import json
import re
from typing import Any

from database.providers_repo import get_provider_runtime_config
from database.whatsapp_web_repo import (
    create_reply_draft,
    get_customer_profile,
    list_customer_messages,
    list_recent_style_examples,
    update_customer_analysis,
    update_message_analysis,
)
from logger import ErrorCode, log_error
from providers.deepseek.client import (
    DeepSeekProviderError,
    send_chat_completion,
)
from backend.services.gateway import execute_external_call


_FENCE_PATTERN = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL | re.IGNORECASE)
_INTENTS = {"price_inquiry", "order", "complaint", "follow_up", "greeting", "other"}
_TONES = {"formal", "darija_casual", "urgent", "frustrated", "neutral"}


def _parse_result(content: str) -> dict[str, Any]:
    text = content.strip()
    match = _FENCE_PATTERN.match(text)
    if match:
        text = match.group(1).strip()
    result = json.loads(text)
    if not isinstance(result, dict):
        raise ValueError("DeepSeek response is not a JSON object.")
    reply = result.get("suggested_reply")
    if not isinstance(reply, str) or not reply.strip():
        raise ValueError("DeepSeek response has no suggested_reply.")
    intent = result.get("intent")
    tone = result.get("tone")
    return {
        "extracted_name": result.get("extracted_name")
        if isinstance(result.get("extracted_name"), str)
        and result.get("extracted_name").strip()
        else None,
        "product": result.get("product")
        if isinstance(result.get("product"), str) and result.get("product").strip()
        else None,
        "intent": intent if intent in _INTENTS else "other",
        "tone": tone if tone in _TONES else "neutral",
        "anomaly_flag": bool(result.get("anomaly_flag", False)),
        "anomaly_reason": result.get("anomaly_reason")
        if isinstance(result.get("anomaly_reason"), str)
        and result.get("anomaly_reason").strip()
        else None,
        "suggested_reply": reply.strip(),
    }


def analyze_inbound_message(
    phone_number: str,
    session_id: str,
    inbound_message_id: int,
    channel_type: str = "whatsapp_web",
) -> dict[str, Any] | None:
    try:
        registry = get_provider_runtime_config("deepseek-ai")
        if (
            registry is None
            or registry.get("enabled") is False
            or registry.get("status") == "DISABLED"
        ):
            log_error(
                ErrorCode.CONFIG_ERR,
                "backend.services.whatsapp_analyzer",
                "DeepSeek provider is not configured or enabled.",
            )
            return None

        profile = get_customer_profile(session_id, phone_number)
        thread = list_customer_messages(session_id, phone_number, limit=15)
        style_examples = list_recent_style_examples(session_id, limit=5)

        system_prompt = (
            "You are a concise WhatsApp conversation analyst. Return ONLY strict JSON "
            "with exactly these keys: extracted_name, product, intent, tone, "
            "anomaly_flag, anomaly_reason, suggested_reply. "
            "extracted_name is only a name explicitly stated by the customer, otherwise null. "
            "intent must be one of price_inquiry, order, complaint, follow_up, greeting, other. "
            "tone must be one of formal, darija_casual, urgent, frustrated, neutral. "
            "suggested_reply must be a natural human-approved draft, not an auto-send command."
        )
        prompt_payload = {
            "customer_profile": profile,
            "thread_last_15": thread,
            "recent_approved_reply_examples": style_examples,
        }
        model = str(
            registry.get("DEEPSEEK_MODEL")
            or registry.get("model_name")
            or "deepseek-flash"
        ).strip() or "deepseek-flash"
        completion = execute_external_call(
            "deepseek",
            "analyze_inbound_message",
            lambda: send_chat_completion(
                [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": json.dumps(prompt_payload, ensure_ascii=False)},
                ],
                model=model,
            ),
            account_or_session=session_id,
        )
        content = completion.get("reply") if isinstance(completion, dict) else None
        if not isinstance(content, str):
            raise ValueError("DeepSeek returned no usable content.")
        result = _parse_result(content)

        update_message_analysis(
            session_id,
            inbound_message_id,
            result["product"],
            result["intent"],
            result["tone"],
            result["anomaly_flag"],
            result["anomaly_reason"],
        )
        update_customer_analysis(
            session_id,
            phone_number,
            result["extracted_name"],
            result["product"],
            result["intent"],
            result["tone"],
            result["anomaly_flag"],
            result["anomaly_reason"],
        )
        draft = create_reply_draft({
            "channel_type": channel_type,
            "session_id": session_id,
            "phone_number": phone_number,
            "trigger_message_id": inbound_message_id,
            "original_draft": result["suggested_reply"],
            "status": "PENDING_APPROVAL",
        })
        return draft
    except DeepSeekProviderError as error:
        log_error(
            getattr(error, "error_code", ErrorCode.META_API_ERR),
            "backend.services.whatsapp_analyzer",
            f"DeepSeek analysis failed: {error}",
        )
        return None
    except (json.JSONDecodeError, ValueError, TypeError) as error:
        log_error(
            ErrorCode.INTERNAL_ERR,
            "backend.services.whatsapp_analyzer",
            f"DeepSeek response parsing failed: {error}",
        )
        return None
    except Exception as error:
        log_error(
            ErrorCode.INTERNAL_ERR,
            "backend.services.whatsapp_analyzer",
            f"WhatsApp analysis failed safely: {type(error).__name__}",
        )
        return None
