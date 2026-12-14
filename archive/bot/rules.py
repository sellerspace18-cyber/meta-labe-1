"""
bot/rules.py
Generates a suggested WhatsApp reply from bot/replies.json,
without sending customer messages or identifiers to external AI providers.
"""

import json
from typing import Any

import config


def load_reply_rules() -> dict[str, Any]:
    """Load keyword reply rules from bot/replies.json."""
    if not config.REPLIES_FILE.exists():
        return {"rules": [], "fallback_use_ai": False}
    with open(config.REPLIES_FILE, "r", encoding="utf-8") as f:
        return json.load(f)


def suggest_reply(incoming_text: str) -> tuple[str, str]:
    """
    Return (suggested_reply, source) using local rules or the safe default.
    Customer message content is never sent to an AI provider.
    """
    text_clean = (incoming_text or "").strip().lower()
    data = load_reply_rules()

    # 1. Check local keyword rules first (fast and free)
    for rule in data.get("rules", []):
        for kw in rule.get("keywords", []):
            if kw.lower() in text_clean:
                return rule["reply"], "rule"

    return (
        "شكراً لتواصلك مع Lalla Boutique! تم استلام رسالتك وسيرد عليك فريقنا في أقرب وقت.",
        "default",
    )