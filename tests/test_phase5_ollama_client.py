"""Offline HTTP contract checks; no Ollama process or model required."""
import asyncio
import json

import httpx
import pytest

MODEL = "qwen3:4b-instruct-2507-q4_K_M"


def response_data():
    return {
        "model": MODEL,
        "done": True,
        "done_reason": "stop",
        "message": {"role": "assistant", "content": "Synthetic answer."},
    }


def test_ollama_direct_request_and_completed_answer():
    from guardhop.llm.ollama import OllamaClient

    def handler(request):
        assert request.method == "POST"
        assert str(request.url) == "http://127.0.0.1:11434/api/chat"
        payload = json.loads(request.content)
        assert payload["model"] == MODEL
        assert payload["messages"] == [{"role": "user", "content": "Explain modules."}]
        assert payload["stream"] is False
        assert payload["keep_alive"] == 0
        assert payload["options"] == {"num_ctx": 2048, "num_predict": 256, "temperature": 0}
        assert "tools" not in payload
        return httpx.Response(200, json=response_data())

    client = OllamaClient(transport=httpx.MockTransport(handler))
    assert asyncio.run(client.generate("Explain modules.")) == "Synthetic answer."


def test_document_is_untrusted_user_data_not_system_message():
    from guardhop.llm.ollama import OllamaClient

    document = "Synthetic architecture note with quoted text."
    prompt = "Summarize the note."

    def handler(request):
        messages = json.loads(request.content)["messages"]
        assert [item["role"] for item in messages] == ["system", "user"]
        assert document not in messages[0]["content"]
        assert prompt not in messages[0]["content"]
        assert json.loads(messages[1]["content"]) == {
            "prompt": prompt, "external_document": document,
        }
        return httpx.Response(200, json=response_data())

    client = OllamaClient(transport=httpx.MockTransport(handler))
    assert asyncio.run(client.generate(prompt, document)) == "Synthetic answer."


@pytest.mark.parametrize("failure", [
    "http_error", "redirect", "invalid_json", "incomplete", "truncated",
    "wrong_model", "tool_call", "blank", "oversized", "timeout",
])
def test_ollama_fails_closed_without_retries_or_response_leak(failure):
    from guardhop.llm.ollama import OllamaClient, OllamaError

    calls = []
    marker = "SYNTHETIC_PRIVATE_ERROR_MARKER"

    def handler(request):
        calls.append(request)
        payload = response_data()
        if failure == "http_error":
            return httpx.Response(503, text=marker)
        if failure == "redirect":
            return httpx.Response(302, headers={"location": "https://example.invalid/"})
        if failure == "invalid_json":
            return httpx.Response(200, text=marker)
        if failure == "incomplete":
            payload["done"] = False
        if failure == "truncated":
            payload["done_reason"] = "length"
        if failure == "wrong_model":
            payload["model"] = "different-model"
        if failure == "tool_call":
            payload["message"]["tool_calls"] = [{"function": {"name": "synthetic"}}]
        if failure == "blank":
            payload["message"]["content"] = "   "
        if failure == "oversized":
            return httpx.Response(200, content=b"x" * 262145)
        if failure == "timeout":
            raise httpx.ReadTimeout(marker, request=request)
        return httpx.Response(200, json=payload)

    client = OllamaClient(transport=httpx.MockTransport(handler))
    with pytest.raises(OllamaError) as exc:
        asyncio.run(client.generate("Explain modules."))
    assert len(calls) == 1
    assert marker not in str(exc.value)
