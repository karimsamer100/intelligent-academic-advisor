"""Concrete provider adapters for the Local LLM layer."""

from __future__ import annotations

import httpx

from app.core.config import Settings
from app.llm.interface import LLMProvider
from app.llm.providers.gemini import GeminiProvider
from app.llm.providers.ollama import OllamaProvider


def build_llm_provider(
    settings: Settings,
    *,
    client: httpx.Client | None = None,
) -> LLMProvider:
    """Select the provider from ``LLM_PROVIDER`` (default: ollama)."""

    if settings.llm_provider == "gemini":
        return GeminiProvider(settings=settings, client=client)
    return OllamaProvider(settings=settings, client=client)


__all__ = ["GeminiProvider", "OllamaProvider", "build_llm_provider"]
