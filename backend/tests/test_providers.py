"""Provider adapters: pricing, simulator behaviour and live-adapter response mapping (SDK clients mocked)."""

from types import SimpleNamespace

import pytest

from app import providers
from app.config import settings
from app.orchestrator import evaluate_condition
from app.providers import LLMRequest, ProviderError
from app.rag import hash_embed


def request(**overrides):
    base = dict(provider="anthropic", model="claude-sonnet-5-5", system="sys", prompt="hello", max_tokens=1024, timeout_seconds=30)
    return LLMRequest(**{**base, **overrides})


def test_cost_estimate_uses_list_prices():
    assert providers.estimate_cost("claude-opus-5-5", 1_000_000, 1_000_000) == 24.0
    assert providers.estimate_cost("claude-haiku-5-5", 2_000, 1_000) == pytest.approx(0.0007)
    assert providers.estimate_cost("unknown-model", 10_000, 10_000) == 0.0


def test_pricing_override(monkeypatch):
    monkeypatch.setattr(settings, "model_pricing_json", '{"custom-model": [1, 2]}')
    assert providers.estimate_cost("custom-model", 1_000_000, 500_000) == 2.0


def test_simulator_classifies_and_flags_risk():
    cls = providers.simulate(request(capability="classifier", context={"message": "Critical outage, API down with 500 errors"}))
    assert cls.data["category"] == "incident" and cls.data["priority"] == "high" and cls.simulated
    review = providers.simulate(request(capability="reviewer", context={"message": "Refund $750 to jane@example.com", "upstream": {}}))
    assert set(review.data["flags"]) == {"financial-or-legal-commitment", "contains-pii", "amount-over-500-usd"}
    assert review.data["requires_approval"] is True


def test_mode_selection(monkeypatch):
    monkeypatch.setattr(settings, "llm_mode", "auto")
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    assert providers.use_simulator("anthropic") is True
    from pydantic import SecretStr

    monkeypatch.setattr(settings, "anthropic_api_key", SecretStr("sk-test"))
    assert providers.use_simulator("anthropic") is False
    monkeypatch.setattr(settings, "llm_mode", "demo")
    assert providers.use_simulator("anthropic") is True


async def test_live_mode_without_key_fails_fast(monkeypatch):
    monkeypatch.setattr(settings, "llm_mode", "live")
    monkeypatch.setattr(settings, "openai_api_key", None)
    with pytest.raises(ProviderError) as err:
        await providers.complete(request(provider="openai", model="gpt-4.1-mini"))
    assert err.value.retryable is False


class _FakeAnthropic:
    last_kwargs: dict = {}

    def __init__(self, stop_reason="end_turn", **_):
        response = SimpleNamespace(
            stop_reason=stop_reason,
            content=[SimpleNamespace(type="thinking"), SimpleNamespace(type="text", text='{"ok": true}')],
            usage=SimpleNamespace(input_tokens=1200, output_tokens=300),
        )

        async def create(**kwargs):
            _FakeAnthropic.last_kwargs = kwargs
            return response

        self.messages = SimpleNamespace(create=create)
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=create))

    async def close(self):
        pass


async def test_anthropic_adapter_maps_usage_and_fallbacks(monkeypatch):
    import anthropic
    from pydantic import SecretStr

    monkeypatch.setattr(settings, "llm_mode", "live")
    monkeypatch.setattr(settings, "anthropic_api_key", SecretStr("sk-ant-test"))
    monkeypatch.setattr(anthropic, "AsyncAnthropic", lambda **kw: _FakeAnthropic())
    result = await providers.complete(request(model="claude-opus-5-5"))
    assert result.text == '{"ok": true}' and not result.simulated
    assert (result.prompt_tokens, result.completion_tokens) == (1200, 300)
    assert result.cost_usd == pytest.approx(1200 / 1e6 * 4 + 300 / 1e6 * 20)
    assert _FakeAnthropic.last_kwargs["fallbacks"] == "default"
    assert "temperature" not in _FakeAnthropic.last_kwargs

    monkeypatch.setattr(anthropic, "AsyncAnthropic", lambda **kw: _FakeAnthropic(stop_reason="refusal"))
    with pytest.raises(ProviderError) as err:
        await providers.complete(request(model="claude-opus-5-5"))
    assert err.value.retryable is False


async def test_openai_adapter_maps_usage(monkeypatch):
    import openai
    from pydantic import SecretStr

    class FakeOpenAI:
        def __init__(self, **_):
            async def create(**kwargs):
                assert kwargs["instructions"] == "sys" and kwargs["max_output_tokens"] == 1024
                return SimpleNamespace(output_text="done", usage=SimpleNamespace(input_tokens=500, output_tokens=50))

            self.responses = SimpleNamespace(create=create)

        async def close(self):
            pass

    monkeypatch.setattr(settings, "llm_mode", "live")
    monkeypatch.setattr(settings, "openai_api_key", SecretStr("sk-test"))
    monkeypatch.setattr(openai, "AsyncOpenAI", FakeOpenAI)
    result = await providers.complete(request(provider="openai", model="gpt-4.1-mini"))
    assert result.text == "done" and result.prompt_tokens == 500 and result.cost_usd == pytest.approx(500 / 1e6 * 0.4 + 50 / 1e6 * 1.6)


def test_condition_operators():
    outputs = {"r": {"risk": 0.7, "flags": ["pii"], "priority": "High", "nested": {"ok": True}}}
    assert evaluate_condition({"source": "r", "field": "risk", "operator": "gte", "value": "0.5"}, outputs)[0]
    assert evaluate_condition({"source": "r", "field": "priority", "operator": "equals", "value": "high"}, outputs)[0]
    assert evaluate_condition({"source": "r", "field": "flags", "operator": "contains", "value": "pii"}, outputs)[0]
    assert evaluate_condition({"source": "r", "field": "nested.ok", "operator": "is_true"}, outputs)[0]
    assert not evaluate_condition({"source": "r", "field": "missing", "operator": "exists"}, outputs)[0]
    assert not evaluate_condition({"source": "r", "field": "priority", "operator": "gt", "value": "1"}, outputs)[0]


def test_hash_embeddings_are_normalised_and_semantic():
    a, b, c = (
        hash_embed("refund approval threshold"),
        hash_embed("refunds need approval above the threshold"),
        hash_embed("pallet scanning at cross-dock"),
    )
    assert sum(v * v for v in a) == pytest.approx(1.0)
    dot = lambda x, y: sum(p * q for p, q in zip(x, y))  # noqa: E731
    assert dot(a, b) > dot(a, c)
