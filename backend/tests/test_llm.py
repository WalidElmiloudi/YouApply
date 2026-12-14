"""LLM provider layer (no network: clients are faked)."""

from types import SimpleNamespace

import anthropic
import httpx

from app.services.llm.anthropic_provider import AnthropicProvider
from app.services.llm.base import HeuristicProvider
from app.services.llm.factory import build_provider
from app.services.llm.openai_compatible import OpenAICompatibleProvider


class FakeMessages:
    def __init__(self, response=None, error=None):
        self.response, self.error, self.calls = response, error, []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return self.response


def _provider(messages: FakeMessages) -> AnthropicProvider:
    provider = AnthropicProvider(api_key="test-key")
    provider.client = SimpleNamespace(beta=SimpleNamespace(messages=messages))
    return provider


def _response(text: str, stop_reason: str = "end_turn"):
    return SimpleNamespace(stop_reason=stop_reason, content=[SimpleNamespace(type="text", text=text)])


def test_factory_defaults_to_heuristic():
    assert isinstance(build_provider(None), HeuristicProvider)
    assert isinstance(build_provider("unknown"), HeuristicProvider)
    assert build_provider("anthropic", api_key="k").model == "claude-opus-5-5"


def test_anthropic_json_uses_structured_output_and_fallbacks():
    messages = FakeMessages(_response('{"subject": "Hi", "body": "Text"}'))
    data = _provider(messages).complete_json("sys", "prompt", {"type": "object"})
    assert data == {"subject": "Hi", "body": "Text"}
    call = messages.calls[0]
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in call["betas"]
    assert "temperature" not in call and "thinking" not in call


def test_anthropic_refusal_and_errors_return_none():
    assert _provider(FakeMessages(_response("", "refusal"))).complete_text("s", "p") is None
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    err = anthropic.APIConnectionError(request=request)
    assert _provider(FakeMessages(error=err)).complete_json("s", "p", {}) is None
    assert _provider(FakeMessages(_response("not json"))).complete_json("s", "p", {}) is None


def test_openai_compatible_provider():
    def handler(request):
        if request.url.path.endswith("/chat/completions"):
            return httpx.Response(200, json={"choices": [{"message": {"content": '{"a": 1}'}}]})
        return httpx.Response(200, json={"data": [{"embedding": [1.0, 0.0]}, {"embedding": [0.0, 1.0]}]})

    provider = OpenAICompatibleProvider(api_key="k", model="m", base_url="http://llm.local/v1")
    provider.http = httpx.Client(base_url="http://llm.local/v1", transport=httpx.MockTransport(handler))
    assert provider.complete_json("s", "p", {}) == {"a": 1}
    assert provider.embed(["x", "y"]) == [[1.0, 0.0], [0.0, 1.0]]
