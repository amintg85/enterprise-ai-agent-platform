"""LLM provider boundary.

Live adapters call the official OpenAI and Anthropic SDKs. When no credential is configured (or
RELAYOPS_LLM_MODE=demo) the deterministic simulator answers instead, so the whole platform works
offline at zero cost. Every result carries token usage, latency and a `simulated` flag so analytics
never mix simulated and live numbers without saying so.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

from .config import settings

# USD per 1M tokens (input, output). Anthropic list prices; OpenAI values are defaults to verify
# against current pricing. Override with RELAYOPS_MODEL_PRICING_JSON.
DEFAULT_PRICING: dict[str, tuple[float, float]] = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4o-mini": (0.15, 0.60),
}
PROVIDER_MODELS = {
    "anthropic": ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"],
    "openai": ["gpt-4.1", "gpt-4.1-mini", "gpt-4o-mini"],
}
# Models that accept Anthropic's server-side refusal fallback.
_FALLBACK_MODELS = {"claude-opus-5-5", "claude-sonnet-5-5"}


def pricing_table() -> dict[str, tuple[float, float]]:
    table = dict(DEFAULT_PRICING)
    if settings.model_pricing_json:
        for model, pair in json.loads(settings.model_pricing_json).items():
            table[model] = (float(pair[0]), float(pair[1]))
    return table


def estimate_cost(model: str, prompt_tokens: int, completion_tokens: int) -> float:
    price = pricing_table().get(model)
    if not price:
        return 0.0
    return round(prompt_tokens / 1_000_000 * price[0] + completion_tokens / 1_000_000 * price[1], 6)


class ProviderError(Exception):
    def __init__(self, message: str, *, retryable: bool):
        super().__init__(message)
        self.retryable = retryable


@dataclass
class LLMRequest:
    provider: str
    model: str
    system: str
    prompt: str
    max_tokens: int
    timeout_seconds: int
    capability: str = "general"
    context: dict[str, Any] = field(default_factory=dict)  # structured inputs used by the simulator


@dataclass
class LLMResult:
    text: str
    data: dict[str, Any]
    prompt_tokens: int
    completion_tokens: int
    latency_ms: int
    simulated: bool
    cost_usd: float = 0.0


def use_simulator(provider: str) -> bool:
    if settings.llm_mode == "demo":
        return True
    if settings.llm_mode == "live":
        return False
    return settings.provider_key(provider) is None


def provider_status() -> dict[str, Any]:
    return {
        "llm_mode": settings.llm_mode,
        "providers": {
            name: {"configured": settings.provider_key(name) is not None, "simulated": use_simulator(name), "models": models}
            for name, models in PROVIDER_MODELS.items()
        },
    }


async def complete(req: LLMRequest, *, realtime: bool = True) -> LLMResult:
    if use_simulator(req.provider):
        result = simulate(req)
        if realtime and settings.demo_latency:
            await asyncio.sleep(min(result.latency_ms, 2500) / 1000)
    elif req.provider == "anthropic":
        result = await _anthropic(req)
    elif req.provider == "openai":
        result = await _openai(req)
    else:
        raise ProviderError(f"Unsupported provider '{req.provider}'", retryable=False)
    result.cost_usd = estimate_cost(req.model, result.prompt_tokens, result.completion_tokens)
    return result


def _require_key(provider: str) -> str:
    key = settings.provider_key(provider)
    if not key:
        raise ProviderError(f"{provider} API key is not configured (RELAYOPS_LLM_MODE=live)", retryable=False)
    return key


async def _anthropic(req: LLMRequest) -> LLMResult:
    import anthropic

    client = anthropic.AsyncAnthropic(api_key=_require_key("anthropic"), timeout=req.timeout_seconds, max_retries=0)
    kwargs: dict[str, Any] = {
        "model": req.model,
        "max_tokens": req.max_tokens,
        "system": req.system,
        "messages": [{"role": "user", "content": req.prompt}],
    }
    started = time.perf_counter()
    try:
        if req.model in _FALLBACK_MODELS:
            response = await client.beta.messages.create(**kwargs, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        else:
            response = await client.messages.create(**kwargs)
    except (anthropic.RateLimitError, anthropic.InternalServerError, anthropic.APITimeoutError, anthropic.APIConnectionError) as exc:
        raise ProviderError(f"Anthropic transient error: {exc.__class__.__name__}", retryable=True) from exc
    except anthropic.APIStatusError as exc:
        raise ProviderError(f"Anthropic error {exc.status_code}: {exc.message}", retryable=exc.status_code >= 500) from exc
    finally:
        await client.close()
    latency = int((time.perf_counter() - started) * 1000)
    if response.stop_reason == "refusal":
        raise ProviderError("Anthropic declined the request (stop_reason=refusal)", retryable=False)
    text = "".join(block.text for block in response.content if block.type == "text")
    return LLMResult(
        text=text,
        data={"text": text},
        prompt_tokens=response.usage.input_tokens,
        completion_tokens=response.usage.output_tokens,
        latency_ms=latency,
        simulated=False,
    )


async def _openai(req: LLMRequest) -> LLMResult:
    import openai

    client = openai.AsyncOpenAI(api_key=_require_key("openai"), timeout=req.timeout_seconds, max_retries=0)
    started = time.perf_counter()
    try:
        response = await client.responses.create(
            model=req.model, instructions=req.system, input=req.prompt, max_output_tokens=req.max_tokens
        )
    except (openai.RateLimitError, openai.InternalServerError, openai.APITimeoutError, openai.APIConnectionError) as exc:
        raise ProviderError(f"OpenAI transient error: {exc.__class__.__name__}", retryable=True) from exc
    except openai.APIStatusError as exc:
        raise ProviderError(f"OpenAI error {exc.status_code}: {exc.message}", retryable=exc.status_code >= 500) from exc
    finally:
        await client.close()
    latency = int((time.perf_counter() - started) * 1000)
    text = response.output_text or ""
    usage = response.usage
    return LLMResult(
        text=text,
        data={"text": text},
        prompt_tokens=usage.input_tokens if usage else 0,
        completion_tokens=usage.output_tokens if usage else 0,
        latency_ms=latency,
        simulated=False,
    )


# ---------------------------------------------------------------------------------------------
# Deterministic simulator. It does real (rule-based) work on the input so outputs are coherent,
# reproducible and drive downstream conditions, but it is clearly labelled as simulated.
# ---------------------------------------------------------------------------------------------
_TOKEN_RE = re.compile(r"[A-Za-z0-9$%']+")
URGENT = {"outage", "down", "breach", "urgent", "critical", "asap", "immediately", "sev1", "escalate", "lawsuit", "legal"}
INCIDENT = {"error", "outage", "down", "500", "failure", "failing", "crash", "latency", "timeout", "incident", "broken"}
BILLING = {"refund", "invoice", "charge", "charged", "billing", "payment", "credit", "chargeback", "price"}
SHIPPING = {"shipment", "delivery", "delivered", "tracking", "package", "courier", "late", "delayed", "warehouse"}
NEGATIVE = {"angry", "unacceptable", "frustrated", "terrible", "worst", "cancel", "disappointed", "furious", "again"}
RISK_TERMS = {"refund", "credit", "legal", "lawsuit", "compensation", "contract", "penalty", "waive", "chargeback"}
PII_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\b\d{3}[-.\s]?\d{3}[-.\s]?\d{4}\b|\b(?:\d[ -]?){13,16}\b")
MONEY_RE = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)")


def estimate_tokens(text: str) -> int:
    return max(1, (len(text) + 3) // 4)


def _words(text: str) -> list[str]:
    return [w.lower() for w in _TOKEN_RE.findall(text)]


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if len(s.strip()) > 20]


def _classify(message: str) -> dict[str, Any]:
    words = set(_words(message))
    scores = {"incident": len(words & INCIDENT), "billing": len(words & BILLING), "shipping": len(words & SHIPPING)}
    category, hits = max(scores.items(), key=lambda kv: kv[1])
    if hits == 0:
        category = "general"
    urgent = len(words & URGENT)
    negative = len(words & NEGATIVE)
    priority = "high" if urgent or (category == "incident" and hits >= 2) else "medium" if negative or hits >= 2 else "low"
    confidence = round(min(0.98, 0.55 + 0.1 * hits + 0.05 * urgent), 2)
    return {
        "category": category,
        "priority": priority,
        "sentiment": "negative" if negative else "neutral",
        "confidence": confidence,
        "route": {"incident": "engineering-oncall", "billing": "finance-ops", "shipping": "logistics", "general": "customer-success"}[
            category
        ],
    }


def _research(message: str, passages: list[dict[str, Any]]) -> dict[str, Any]:
    query = set(_words(message)) - {"the", "a", "and", "to", "of", "is", "for", "my", "we", "our", "i", "it", "in", "on"}
    findings = []
    for passage in passages:
        ranked = sorted(_sentences(passage["content"]), key=lambda s: len(query & set(_words(s))), reverse=True)
        if ranked:
            findings.append({"document": passage["document"], "excerpt": ranked[0][:280], "score": passage.get("score")})
    return {
        "findings": findings[:4],
        "sources": sorted({f["document"] for f in findings}),
        "coverage": "grounded" if findings else "no-matching-knowledge",
    }


def _draft(message: str, upstream: dict[str, Any]) -> dict[str, Any]:
    classification = next((o for o in upstream.values() if isinstance(o, dict) and "category" in o), {})
    research = next((o for o in upstream.values() if isinstance(o, dict) and "findings" in o), {})
    category = classification.get("category", "general")
    opener = {
        "incident": "Thanks for flagging this. Our engineering on-call team is investigating the issue now.",
        "billing": "Thanks for reaching out about your account charges. I've reviewed the details you shared.",
        "shipping": "Thanks for your patience. I've checked the latest status of your shipment.",
        "general": "Thanks for getting in touch. Here is what we can do.",
    }[category]
    policy = " ".join(f["excerpt"] for f in research.get("findings", [])[:2])
    body = f"{opener} {('Per our policy: ' + policy) if policy else ''}".strip()
    amounts = [float(a.replace(",", "")) for a in MONEY_RE.findall(message)]
    if category == "billing" and amounts:
        body += f" I've opened a review for the ${max(amounts):,.2f} in question and will confirm the outcome within 2 business days."
    body += " We'll keep you updated at every step."
    return {
        "draft": body,
        "tone": "empathetic" if classification.get("sentiment") == "negative" else "professional",
        "citations": research.get("sources", []),
    }


def _review(message: str, upstream: dict[str, Any]) -> dict[str, Any]:
    draft = next((o.get("draft", "") for o in upstream.values() if isinstance(o, dict) and "draft" in o), "")
    corpus = f"{message} {draft}"
    words = set(_words(corpus))
    flags = []
    if words & RISK_TERMS:
        flags.append("financial-or-legal-commitment")
    if PII_RE.search(corpus):
        flags.append("contains-pii")
    amounts = [float(a.replace(",", "")) for a in MONEY_RE.findall(corpus)]
    if amounts and max(amounts) >= 500:
        flags.append("amount-over-500-usd")
    risk = min(0.95, round(0.15 + 0.25 * len(flags), 2))
    return {
        "risk_score": risk,
        "flags": flags,
        "requires_approval": risk >= 0.5,
        "decision": "needs-human-review" if risk >= 0.5 else "auto-approve",
    }


def _summarize(message: str) -> dict[str, Any]:
    sentences = _sentences(message) or [message.strip()]
    summary = " ".join(sentences[:2])[:400]
    return {"summary": summary, "key_terms": sorted(set(_words(message)) & (INCIDENT | BILLING | SHIPPING | URGENT))[:8]}


def simulate(req: LLMRequest) -> LLMResult:
    message = str(req.context.get("message", ""))
    upstream = req.context.get("upstream", {})
    passages = req.context.get("passages", [])
    handlers = {
        "classifier": lambda: _classify(message),
        "researcher": lambda: _research(message, passages),
        "writer": lambda: _draft(message, upstream),
        "reviewer": lambda: _review(message, upstream),
    }
    data = handlers.get(req.capability, lambda: _summarize(message))()
    text = data.get("draft") or data.get("summary") or json.dumps(data)
    data["text"] = text
    prompt_tokens = estimate_tokens(req.system) + estimate_tokens(req.prompt)
    completion_tokens = estimate_tokens(json.dumps(data))
    # Deterministic simulated latency (time-to-first-token + per-token generation), clearly flagged as simulated.
    jitter = int(hashlib.sha256((req.model + req.prompt).encode()).hexdigest()[:4], 16) % 180
    latency = 220 + jitter + completion_tokens * 6
    return LLMResult(
        text=text, data=data, prompt_tokens=prompt_tokens, completion_tokens=completion_tokens, latency_ms=latency, simulated=True
    )
