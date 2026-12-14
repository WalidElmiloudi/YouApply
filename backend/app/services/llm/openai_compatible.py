"""Provider for any OpenAI-compatible HTTP API (OpenAI, Ollama, Groq, Mistral, LM Studio...)."""

import json
import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(
        self, api_key: str | None, model: str | None, base_url: str | None, embedding_model: str | None = None
    ) -> None:
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.model = model or "gpt-4o-mini"
        self.embedding_model = embedding_model or "text-embedding-3-small"
        headers = {"Content-Type": "application/json"}
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        self.http = httpx.Client(base_url=self.base_url, headers=headers, timeout=120.0)

    def _chat(self, system: str, prompt: str, max_tokens: int, json_mode: bool) -> str | None:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        try:
            response = self.http.post("/chat/completions", json=body)
            response.raise_for_status()
            return response.json()["choices"][0]["message"]["content"]
        except (httpx.HTTPError, KeyError, IndexError, ValueError) as exc:
            logger.warning("OpenAI-compatible request failed: %s", type(exc).__name__)
            return None

    def complete_text(self, system: str, prompt: str, max_tokens: int = 2000) -> str | None:
        return self._chat(system, prompt, max_tokens, json_mode=False)

    def complete_json(self, system: str, prompt: str, schema: dict[str, Any], max_tokens: int = 4000) -> dict | None:
        instructions = f"{prompt}\n\nReturn only a JSON object matching this JSON schema:\n{json.dumps(schema)}"
        text = self._chat(system, instructions, max_tokens, json_mode=True)
        if not text:
            return None
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return None
        return data if isinstance(data, dict) else None

    def embed(self, texts: list[str]) -> list[list[float]] | None:
        try:
            response = self.http.post("/embeddings", json={"model": self.embedding_model, "input": texts})
            response.raise_for_status()
            return [item["embedding"] for item in response.json()["data"]]
        except (httpx.HTTPError, KeyError, ValueError):
            return None
