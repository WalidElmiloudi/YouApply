"""Resolve the LLM provider for a user (user settings override environment defaults)."""

import logging

from app.core.config import settings
from app.core.security import decrypt_secret
from app.services.llm.base import HeuristicProvider, LLMProvider

logger = logging.getLogger(__name__)

PROVIDERS = ("heuristic", "anthropic", "openai_compatible")


def build_provider(
    provider: str | None, model: str | None = None, api_key: str | None = None, base_url: str | None = None
) -> LLMProvider:
    provider = (provider or "heuristic").lower()
    try:
        if provider == "anthropic":
            from app.services.llm.anthropic_provider import AnthropicProvider

            return AnthropicProvider(api_key=api_key or None, model=model or None, base_url=base_url or None)
        if provider == "openai_compatible":
            from app.services.llm.openai_compatible import OpenAICompatibleProvider

            return OpenAICompatibleProvider(api_key=api_key, model=model, base_url=base_url)
    except Exception:  # noqa: BLE001 - a misconfigured provider must never break the pipeline
        logger.exception("Could not initialise LLM provider %s; using heuristic", provider)
    return HeuristicProvider()


def provider_for_user(automation) -> LLMProvider:
    """automation: AutomationSettings | None."""
    if automation is not None and automation.llm_provider:
        return build_provider(
            automation.llm_provider,
            automation.llm_model,
            decrypt_secret(automation.llm_api_key_encrypted),
            automation.llm_base_url,
        )
    return build_provider(settings.llm_provider, settings.llm_model, settings.llm_api_key, settings.llm_base_url)
