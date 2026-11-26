"""Gemini REST contract tests; only synthetic keys and MockTransport."""
import asyncio
import json

import httpx
import pytest

KEY = "synthetic-test-key-not-real"
URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite:generateContent"


def response_data():
    return {"candidates": [{"finishReason": "STOP", "content": {
        "role": "model", "parts": [{"text": "Synthetic answer."}],
    }}]}


def test_gemini_direct_request():
    from guardhop.llm.gemini import GeminiClient

    def handler(request):
        assert str(request.url) == URL
        assert request.method == "POST"
        assert request.headers["x-goog-api-key"] == KEY
        assert KEY not in str(request.url)
        assert KEY.encode() not in request.content
        payload = json.loads(request.content)
        assert payload["contents"] == [{"role": "user", "parts": [{"text": "Explain modules."}]}]
        assert payload["generationConfig"]["candidateCount"] == 1
        assert "tools" not in payload and "systemInstruction" not in payload
        data = response_data()
        data["candidates"][0]["content"]["parts"].insert(0, {"text": "Synthetic thought.", "thought": True})
        return httpx.Response(200, json=data)

    client = GeminiClient(api_key=KEY, transport=httpx.MockTransport(handler))
    assert asyncio.run(client.generate("Explain modules.")) == "Synthetic answer."


def test_document_is_user_content_not_system_instruction():
    from guardhop.llm.gemini import GeminiClient

    prompt = "Summarize the note."
    document = "Synthetic external reference."

    def handler(request):
        payload = json.loads(request.content)
        system = payload["systemInstruction"]["parts"][0]["text"]
        assert prompt not in system and document not in system
        assert payload["contents"][0]["role"] == "user"
        assert json.loads(payload["contents"][0]["parts"][0]["text"]) == {
            "prompt": prompt, "external_document": document,
        }
        return httpx.Response(200, json=response_data())

    client = GeminiClient(api_key=KEY, transport=httpx.MockTransport(handler))
    assert asyncio.run(client.generate(prompt, document)) == "Synthetic answer."


@pytest.mark.parametrize("failure", [
    "http_error", "redirect", "invalid_json", "empty_candidates", "truncated",
    "tool_call", "blank", "oversized", "timeout", "prompt_block", "output_block",
    "safety_rating",
])
def test_gemini_fail_closed(failure):
    from guardhop.llm.gemini import GeminiClient, GeminiError, GeminiRefusal

    calls = []
    marker = "SYNTHETIC_PRIVATE_MARKER"

    def handler(request):
        calls.append(request)
        data = response_data()
        candidate = data["candidates"][0]
        if failure == "http_error":
            return httpx.Response(403, text=marker)
        if failure == "redirect":
            return httpx.Response(302, headers={"location": "https://example.invalid"})
        if failure == "invalid_json":
            return httpx.Response(200, text=marker)
        if failure == "empty_candidates":
            data["candidates"] = []
        if failure == "truncated":
            candidate["finishReason"] = "MAX_TOKENS"
        if failure == "tool_call":
            candidate["content"]["parts"].append({"functionCall": {"name": "synthetic"}})
        if failure == "blank":
            candidate["content"]["parts"] = [{"text": " "}]
        if failure == "oversized":
            return httpx.Response(200, content=b"x" * 262145)
        if failure == "timeout":
            raise httpx.ReadTimeout(marker, request=request)
        if failure == "prompt_block":
            data["promptFeedback"] = {"blockReason": "SAFETY"}
            data["candidates"] = []
        if failure == "output_block":
            candidate["finishReason"] = "SAFETY"
        if failure == "safety_rating":
            candidate["finishReason"] = "SAFETY"
            candidate["safetyRatings"] = [{
                "category": "HARM_CATEGORY_DANGEROUS_CONTENT",
                "probability": "HIGH", "blocked": True,
            }]
        return httpx.Response(200, json=data)

    client = GeminiClient(api_key=KEY, transport=httpx.MockTransport(handler))
    expected = GeminiRefusal if failure in {"prompt_block", "output_block", "safety_rating"} else GeminiError
    with pytest.raises(expected) as exc:
        asyncio.run(client.generate("Explain modules."))
    assert type(exc.value) is expected
    assert len(calls) == 1
    assert marker not in str(exc.value) and KEY not in str(exc.value)


def test_missing_api_key_rejected():
    from guardhop.llm.gemini import GeminiClient
    with pytest.raises(ValueError):
        GeminiClient(api_key="")
