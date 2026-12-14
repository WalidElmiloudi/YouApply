"""Claude provider using the official Anthropic Python SDK."""

import json
import logging
from typing import Any

import anthropic

logger = logging.getLogger(__name__)

DEFAULT_MODEL = "claude-opus-5-5"
_FALLBACK_BETA = "server-side-fallback-2026-07-01"
# JSON-schema keywords structured outputs do not accept (the SDK's parse() helper strips them too).
_UNSUPPORTED = {
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "minLength",
    "maxLength",
    "pattern",
    "minItems",
    "maxItems",
    "uniqueItems",
}


def strict_schema(schema: Any) -> Any:
    """Adapt a JSON schema to structured outputs: every object closed, unsupported constraints removed."""
    if isinstance(schema, list):
        return [strict_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    out = {k: strict_schema(v) for k, v in schema.items() if k not in _UNSUPPORTED}
    if out.get("type") == "object" or "properties" in out:
        out["additionalProperties"] = False
    return out


class AnthropicProvider:
    name = "anthropic"

    def __init__(self, api_key: str | None = None, model: str | None = None, base_url: str | None = None) -> None:
        kwargs: dict[str, Any] = {"max_retries": 2, "timeout": 120.0}
        if api_key:
            kwargs["api_key"] = api_key
        if base_url:
            kwargs["base_url"] = base_url
        self.client = anthropic.Anthropic(**kwargs)
        self.model = model or DEFAULT_MODEL

    def _create(self, **params: Any):
        # Server-side refusal fallbacks are enabled by default; the API re-runs a declined
        # request on a fallback model inside the same call.
        return self.client.beta.messages.create(
            model=self.model,
            betas=[_FALLBACK_BETA],
            fallbacks="default",
            output_config={"effort": "low", **params.pop("output_config", {})},
            **params,
        )

    @staticmethod
    def _text(response) -> str | None:
        if response.stop_reason == "refusal":
            logger.warning("LLM request refused (request id %s)", getattr(response, "_request_id", "?"))
            return None
        parts = [block.text for block in response.content if block.type == "text"]
        return "".join(parts) or None

    def complete_text(self, system: str, prompt: str, max_tokens: int = 2000) -> str | None:
        try:
            response = self._create(
                max_tokens=max(max_tokens, 4000),
                system=system,
                messages=[{"role": "user", "content": prompt}],
            )
        except anthropic.APIConnectionError:
            logger.warning("Anthropic API unreachable")
            return None
        except anthropic.RateLimitError:
            logger.warning("Anthropic API rate limit reached")
            return None
        except anthropic.APIStatusError as exc:
            logger.warning("Anthropic API error %s", exc.status_code)
            return None
        except Exception as exc:  # noqa: BLE001 - e.g. missing credentials; the caller falls back to rules
            logger.warning("Anthropic request failed: %s", type(exc).__name__)
            return None
        return self._text(response)

    def complete_json(self, system: str, prompt: str, schema: dict[str, Any], max_tokens: int = 4000) -> dict | None:
        try:
            response = self._create(
                max_tokens=max(max_tokens, 8000),
                system=system,
                messages=[{"role": "user", "content": prompt}],
                output_config={"format": {"type": "json_schema", "schema": strict_schema(schema)}},
            )
        except anthropic.APIConnectionError:
            logger.warning("Anthropic API unreachable")
            return None
        except anthropic.RateLimitError:
            logger.warning("Anthropic API rate limit reached")
            return None
        except anthropic.APIStatusError as exc:
            logger.warning("Anthropic API error %s", exc.status_code)
            return None
        except Exception as exc:  # noqa: BLE001 - e.g. missing credentials; the caller falls back to rules
            logger.warning("Anthropic request failed: %s", type(exc).__name__)
            return None
        text = self._text(response)
        if not text:
            return None
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            logger.warning("Anthropic returned invalid JSON")
            return None
        return data if isinstance(data, dict) else None

    def embed(self, texts: list[str]) -> list[list[float]] | None:
        return None  # No embeddings endpoint: the matcher uses its local similarity instead.
