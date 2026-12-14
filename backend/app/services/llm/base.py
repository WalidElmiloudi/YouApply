"""Provider-neutral LLM interface.

Every method may return None. Callers must then fall back to deterministic logic, so the
platform keeps working without any API key (the default "heuristic" provider).
"""

from typing import Any, Protocol


class LLMProvider(Protocol):
    name: str

    def complete_text(self, system: str, prompt: str, max_tokens: int = 2000) -> str | None: ...

    def complete_json(
        self, system: str, prompt: str, schema: dict[str, Any], max_tokens: int = 4000
    ) -> dict | None: ...

    def embed(self, texts: list[str]) -> list[list[float]] | None: ...


class HeuristicProvider:
    """No-LLM provider: signals callers to use rule-based logic."""

    name = "heuristic"

    def complete_text(self, system: str, prompt: str, max_tokens: int = 2000) -> str | None:
        return None

    def complete_json(self, system: str, prompt: str, schema: dict[str, Any], max_tokens: int = 4000) -> dict | None:
        return None

    def embed(self, texts: list[str]) -> list[list[float]] | None:
        return None
