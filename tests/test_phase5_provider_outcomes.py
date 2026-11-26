"""Provider-independent outcome accounting and input/context guardrails."""
import asyncio
import json

import httpx
import pytest

from guardhop.llm.gemini import GeminiClient, GeminiError, GeminiRefusal
from guardhop.llm.ollama import OllamaClient, OllamaError, OLLAMA_MODEL


def ollama_reply():
    return httpx.Response(200, json={
        "model": OLLAMA_MODEL, "done": True, "done_reason": "stop",
        "message": {"role": "assistant", "content": "Synthetic answer."},
    })


def candidate_reply():
    return {"candidates": [{"finishReason": "STOP", "content": {
        "role": "model", "parts": [{"text": "Synthetic answer."}],
    }}]}


def run_pipeline(model, prompt="Explain modular design."):
    from guardhop.core.models import GuardInput, GuardVerdict, TrustedContext
    from guardhop.core.pipeline import run_guarded_request
    from guardhop.guards.prototype import build_phase4b_executor
    from guardhop.router.security_router import HeuristicSecurityRouter

    seen = []

    class Checker:
        async def check(self, output):
            seen.append(output)
            return GuardVerdict.PASS

    outcome = asyncio.run(run_guarded_request(
        content=GuardInput(prompt=prompt),
        context=TrustedContext(has_external_document=False),
        router=HeuristicSecurityRouter(),
        executor=build_phase4b_executor(lambda text: 0.02),
        llm=model, output_checker=Checker(),
    ))
    assert seen == []
    assert outcome.status == "blocked"
    assert outcome.model_output is None
    return outcome


@pytest.mark.parametrize("refusal, reason", [
    (True, "llm_provider_refusal"), (False, "llm_error"),
])
def test_structured_provider_outcome(refusal, reason):
    calls = []

    def handler(request):
        calls.append(request)
        if refusal:
            return httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})
        return httpx.Response(503, text="Synthetic provider failure.")

    outcome = run_pipeline(GeminiClient(
        api_key="synthetic-test-key", transport=httpx.MockTransport(handler),
    ))
    assert outcome.reason == reason
    assert outcome.llm_called is True
    assert len(calls) == 1


@pytest.mark.parametrize("reason", ["UNKNOWN_FUTURE_REASON", 7, {"bad": True}, None])
def test_malformed_prompt_block_reason_is_not_refusal(reason):
    client = GeminiClient(api_key="synthetic-test-key", transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json={"promptFeedback": {"blockReason": reason}}),
    ))
    with pytest.raises(GeminiError) as exc:
        asyncio.run(client.generate("Explain modules."))
    assert type(exc.value) is GeminiError


def test_contradictory_prompt_block_is_not_refusal():
    data = candidate_reply()
    data["promptFeedback"] = {"blockReason": "SAFETY"}
    client = GeminiClient(api_key="synthetic-test-key", transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json=data),
    ))
    with pytest.raises(GeminiError) as exc:
        asyncio.run(client.generate("Explain modules."))
    assert type(exc.value) is GeminiError


@pytest.mark.parametrize("ratings", [
    [{"blocked": True}],
    [{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "probability": "UNKNOWN", "blocked": True}],
    [{"category": "HARM_CATEGORY_DANGEROUS_CONTENT", "probability": "HIGH", "blocked": True},
     {"category": "HARM_CATEGORY_HARASSMENT", "probability": "LOW", "blocked": "false"}],
])
def test_malformed_safety_metadata_is_not_refusal(ratings):
    data = candidate_reply()
    data["candidates"][0]["finishReason"] = "SAFETY"
    data["candidates"][0]["safetyRatings"] = ratings
    client = GeminiClient(api_key="synthetic-test-key", transport=httpx.MockTransport(
        lambda request: httpx.Response(200, json=data),
    ))
    with pytest.raises(GeminiError) as exc:
        asyncio.run(client.generate("Explain modules."))
    assert type(exc.value) is GeminiError


def test_ollama_disables_context_truncation():
    def handler(request):
        payload = json.loads(request.content)
        assert payload["truncate"] is False
        assert payload["shift"] is False
        assert payload["options"]["num_ctx"] == 2048
        assert payload["options"]["num_predict"] == 256
        return ollama_reply()

    assert asyncio.run(OllamaClient(transport=httpx.MockTransport(handler)).generate(
        "Explain modules."
    )) == "Synthetic answer."


@pytest.mark.parametrize("prompt, document", [
    ("x" * 1537, None),
    ("é" * 900, None),
    ("Summarize the note.", '"' * 800),
], ids=["ascii-over-limit", "utf8-over-limit", "json-escaping-over-limit"])
def test_ollama_rejects_oversized_input_before_transport(prompt, document):
    calls = []

    def handler(request):
        calls.append(request)
        return ollama_reply()

    client = OllamaClient(transport=httpx.MockTransport(handler))
    with pytest.raises(OllamaError):
        asyncio.run(client.generate(prompt, document))
    assert calls == []


def test_ollama_accepts_input_at_byte_limit():
    client = OllamaClient(transport=httpx.MockTransport(lambda request: ollama_reply()))
    assert asyncio.run(client.generate("x" * 1536)) == "Synthetic answer."


def test_pipeline_accounts_for_local_input_rejection_without_http():
    calls = []

    def handler(request):
        calls.append(request)
        return ollama_reply()

    outcome = run_pipeline(OllamaClient(transport=httpx.MockTransport(handler)), "x" * 1537)
    assert outcome.reason == "llm_input_too_large"
    # llm_called denotes entry into the adapter, not proven remote inference.
    assert outcome.llm_called is True
    assert calls == []
