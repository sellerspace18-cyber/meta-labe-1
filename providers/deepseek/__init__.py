"""Official DeepSeek provider adapter."""

from providers.deepseek.client import DeepSeekProviderError, send_chat_completion

__all__ = ["DeepSeekProviderError", "send_chat_completion"]

