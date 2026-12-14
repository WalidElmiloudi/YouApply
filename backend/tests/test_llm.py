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


def test_schemas_are_adapted_for_structured_outputs():
    from app.services.cv_parser.pipeline import PROFILE_SCHEMA
    from app.services.email_generator.generator import EMAIL_SCHEMA
    from app.services.job_matching.analyzer import ANALYSIS_SCHEMA
    from app.services.llm.anthropic_provider import strict_schema

    def walk(node):
        if isinstance(node, dict):
            if node.get("type") == "object" or "properties" in node:
                assert node["additionalProperties"] is False
            assert not {"minimum", "maximum", "minLength", "maxLength"} & node.keys()
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    for schema in (PROFILE_SCHEMA, EMAIL_SCHEMA, ANALYSIS_SCHEMA):
        walk(strict_schema(schema))

    messages = FakeMessages(_response('{"subject": "s", "body": "b"}'))
    _provider(messages).complete_json("s", "p", EMAIL_SCHEMA)
    walk(messages.calls[0]["output_config"]["format"]["schema"])


def test_missing_credentials_fall_back_to_rules():
    messages = FakeMessages(error=TypeError("Could not resolve authentication method"))
    assert _provider(messages).complete_json("s", "p", {}) is None
    assert _provider(messages).complete_text("s", "p") is None


def test_llm_job_analysis_only_for_promising_jobs(client, onboarded, db, monkeypatch):
    """Cost control: the LLM is consulted only for eligible jobs whose rule score is at least 50."""
    from sqlalchemy import select

    from app.models import JobMatch, JobOffer, User
    from app.services.job_matching import service as matching

    calls = []

    class CountingLLM:
        name = "fake"

        def complete_json(self, system, prompt, schema, max_tokens=4000):
            calls.append(prompt[:40])
            return {"required_skills": [], "preferred_skills": [], "responsibilities": []}

        def embed(self, texts):
            return None

    monkeypatch.setattr(matching, "provider_for_user", lambda automation: CountingLLM())
    for job in db.scalars(select(JobOffer)):
        job.analysis = {}
    db.commit()
    user = db.scalar(select(User))
    matching.match_jobs_for_user(db, user, rematch=True)
    matches = list(db.scalars(select(JobMatch)))
    promising = [m for m in matches if m.eligible and m.score >= 40]
    assert 0 < len(calls) <= len(promising) < len(matches)
    calls.clear()
    matching.match_jobs_for_user(db, user, rematch=True)
    assert calls == []  # analysis cached with llm_checked
