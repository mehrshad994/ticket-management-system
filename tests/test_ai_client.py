
import json

import httpx
import pytest

import ai.client as client_module

from ai.client import LLMClient, LLMResponse, ToolCall

from utils.exceptions import (
    LLMConfigurationError,
    LLMRequestError
)


# --------------------------------------------------
# HELPERS
# --------------------------------------------------

def build_client(provider, transport, model="test-model"):

    return LLMClient(
        provider=provider,
        model=model,
        api_key="test-key",
        transport=transport
    )


def openrouter_response(payload):

    return httpx.Response(
        status_code=200,
        json=payload
    )


def gemini_response(payload):

    return httpx.Response(
        status_code=200,
        json=payload
    )


# --------------------------------------------------
# CONFIGURATION
# --------------------------------------------------

def test_unsupported_provider_is_rejected():

    with pytest.raises(LLMConfigurationError):
        LLMClient(
            provider="unknown",
            model="some-model",
            api_key="key"
        )


def test_empty_api_key_is_rejected():

    with pytest.raises(LLMConfigurationError):
        LLMClient(
            provider="openrouter",
            model="some-model",
            api_key="   "
        )


def test_from_environment_without_keys(monkeypatch):

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("LLM_PROVIDER", raising=False)

    with pytest.raises(LLMConfigurationError):
        LLMClient.from_environment()


def test_from_environment_detects_gemini(monkeypatch):

    monkeypatch.setenv("GEMINI_API_KEY", "gemini-key")
    monkeypatch.delenv("LLM_PROVIDER", raising=False)

    client = LLMClient.from_environment()

    try:
        assert client.provider == "gemini"
        assert client.api_key == "gemini-key"

    finally:
        client.close()


# --------------------------------------------------
# OPENROUTER / OPENAI-COMPATIBLE
# --------------------------------------------------

def test_openrouter_chat_returns_content():

    def handler(request):

        assert request.url.path == "/api/v1/chat/completions"

        assert (
            request.headers["Authorization"]
            == "Bearer test-key"
        )

        return openrouter_response({
            "model": "some/model",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "hello from the model"
                    }
                }
            ],
            "usage": {
                "prompt_tokens": 10,
                "completion_tokens": 5
            }
        })

    client = build_client(
        "openrouter",
        httpx.MockTransport(handler)
    )

    response = client.chat(
        messages=[{"role": "user", "content": "hi"}]
    )

    assert isinstance(response, LLMResponse)
    assert response.content == "hello from the model"
    assert response.model == "some/model"
    assert response.input_tokens == 10
    assert response.output_tokens == 5
    assert not response.has_tool_calls


def test_openrouter_parses_tool_calls():

    def handler(request):

        return openrouter_response({
            "model": "some/model",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": "call_1",
                                "function": {
                                    "name": "get_ticket",
                                    "arguments": '{"ticket_id": 7}'
                                }
                            }
                        ]
                    }
                }
            ],
            "usage": {}
        })

    client = build_client(
        "openrouter",
        httpx.MockTransport(handler)
    )

    response = client.chat(
        messages=[{"role": "user", "content": "status of 7"}],
        tools=[
            {
                "type": "function",
                "function": {
                    "name": "get_ticket",
                    "description": "Fetch a ticket",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "ticket_id": {"type": "integer"}
                        }
                    }
                }
            }
        ]
    )

    assert response.has_tool_calls

    tool_call = response.tool_calls[0]

    assert isinstance(tool_call, ToolCall)
    assert tool_call.name == "get_ticket"
    assert tool_call.arguments == {"ticket_id": 7}


# --------------------------------------------------
# GEMINI
# --------------------------------------------------

def test_gemini_chat_returns_content():

    def handler(request):

        assert "generateContent" in request.url.path
        assert request.url.params["key"] == "test-key"

        return gemini_response({
            "modelVersion": "gemini-test",
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [{"text": "gemini says hi"}]
                    }
                }
            ],
            "usageMetadata": {
                "promptTokenCount": 8,
                "candidatesTokenCount": 4
            }
        })

    client = build_client(
        "gemini",
        httpx.MockTransport(handler)
    )

    response = client.chat(
        messages=[
            {"role": "system", "content": "be brief"},
            {"role": "user", "content": "hi"}
        ]
    )

    assert response.content == "gemini says hi"
    assert response.model == "gemini-test"
    assert response.input_tokens == 8
    assert response.output_tokens == 4


def test_gemini_parses_function_calls():

    def handler(request):

        return gemini_response({
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [
                            {
                                "functionCall": {
                                    "name": "search_tickets",
                                    "args": {"keyword": "refund"}
                                }
                            }
                        ]
                    }
                }
            ],
            "usageMetadata": {}
        })

    client = build_client(
        "gemini",
        httpx.MockTransport(handler)
    )

    response = client.chat(
        messages=[{"role": "user", "content": "find refunds"}]
    )

    assert response.has_tool_calls
    assert response.tool_calls[0].name == "search_tickets"
    assert response.tool_calls[0].arguments == {
        "keyword": "refund"
    }


def test_gemini_system_message_becomes_instruction():

    captured = {}

    def handler(request):

        captured["payload"] = request.read()

        return gemini_response({
            "candidates": [
                {
                    "content": {
                        "parts": [{"text": "ok"}]
                    }
                }
            ],
            "usageMetadata": {}
        })

    client = build_client(
        "gemini",
        httpx.MockTransport(handler)
    )

    client.chat(
        messages=[
            {"role": "system", "content": "You are a helper."},
            {"role": "user", "content": "hello"}
        ]
    )

    assert b"You are a helper." in captured["payload"]
    assert b"systemInstruction" in captured["payload"]


# --------------------------------------------------
# ERRORS AND RETRIES
# --------------------------------------------------

def test_client_error_is_not_retried():

    calls = []

    def handler(request):

        calls.append(request)

        return httpx.Response(
            status_code=400,
            text="bad request"
        )

    client = build_client(
        "openrouter",
        httpx.MockTransport(handler)
    )

    with pytest.raises(LLMRequestError):
        client.chat(
            messages=[{"role": "user", "content": "hi"}]
        )

    assert len(calls) == 1


def test_transient_error_is_retried(
    monkeypatch
):

    monkeypatch.setattr(
        client_module,
        "RETRY_BACKOFF_SECONDS",
        0
    )

    calls = []

    def handler(request):

        calls.append(request)

        if len(calls) == 1:
            return httpx.Response(status_code=429)

        return openrouter_response({
            "model": "some/model",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "recovered"
                    }
                }
            ],
            "usage": {}
        })

    client = build_client(
        "openrouter",
        httpx.MockTransport(handler)
    )

    response = client.chat(
        messages=[{"role": "user", "content": "hi"}]
    )

    assert response.content == "recovered"
    assert len(calls) == 2


def test_retries_are_exhausted(
    monkeypatch
):

    monkeypatch.setattr(
        client_module,
        "RETRY_BACKOFF_SECONDS",
        0
    )

    def handler(request):

        return httpx.Response(status_code=503)

    client = LLMClient(
        provider="openrouter",
        model="test-model",
        api_key="test-key",
        max_retries=2,
        transport=httpx.MockTransport(handler)
    )

    with pytest.raises(LLMRequestError):
        client.chat(
            messages=[{"role": "user", "content": "hi"}]
        )


def test_daily_quota_fails_fast_without_retry(
    monkeypatch
):

    monkeypatch.setattr(
        client_module,
        "RETRY_BACKOFF_SECONDS",
        0
    )

    calls = []

    def handler(request):

        calls.append(request)

        return httpx.Response(
            status_code=429,
            json={
                "error": {
                    "message": (
                        "You exceeded your current quota. "
                        "Please retry in 4h29m15s."
                    )
                }
            }
        )

    client = build_client(
        "openrouter",
        httpx.MockTransport(handler)
    )

    with pytest.raises(LLMRequestError, match="quota"):
        client.chat(
            messages=[{"role": "user", "content": "hi"}]
        )

    # A daily quota must not be retried.
    assert len(calls) == 1


def test_ping_returns_metadata():

    def handler(request):

        return openrouter_response({
            "model": "some/model",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "ok"
                    }
                }
            ],
            "usage": {
                "prompt_tokens": 3,
                "completion_tokens": 1
            }
        })

    client = build_client(
        "openrouter",
        httpx.MockTransport(handler)
    )

    result = client.ping()

    assert result["provider"] == "openrouter"
    assert result["model"] == "some/model"
    assert result["content"] == "ok"
    assert result["latency_ms"] >= 0


# --------------------------------------------------
# THOUGHT SIGNATURES (Gemini thinking models)
# --------------------------------------------------

def test_gemini_captures_thought_signature():

    def handler(request):

        return gemini_response({
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [
                            {
                                "functionCall": {
                                    "name": "get_ticket",
                                    "args": {"ticket_id": 1}
                                },
                                "thoughtSignature": "sig-abc-123"
                            }
                        ]
                    }
                }
            ],
            "usageMetadata": {}
        })

    client = build_client(
        "gemini",
        httpx.MockTransport(handler)
    )

    response = client.chat(
        messages=[{"role": "user", "content": "status"}]
    )

    assert (
        response.tool_calls[0].thought_signature
        == "sig-abc-123"
    )


def test_gemini_replays_thought_signature():

    captured = []

    def handler(request):

        captured.append(
            json.loads(request.read())
        )

        return gemini_response({
            "candidates": [
                {
                    "content": {
                        "role": "model",
                        "parts": [
                            {
                                "functionCall": {
                                    "name": "get_ticket",
                                    "args": {"ticket_id": 1}
                                },
                                "thoughtSignature": "sig-abc-123"
                            }
                        ]
                    }
                }
            ],
            "usageMetadata": {}
        })

    client = build_client(
        "gemini",
        httpx.MockTransport(handler)
    )

    first = client.chat(
        messages=[{"role": "user", "content": "status"}]
    )

    signature = first.tool_calls[0].thought_signature

    # Replay the conversation the way the agent does.
    client.chat(
        messages=[
            {"role": "user", "content": "status"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "get_ticket",
                            "arguments": '{"ticket_id": 1}'
                        },
                        "thought_signature": signature
                    }
                ]
            },
            {
                "role": "tool",
                "tool_call_id": "call_1",
                "name": "get_ticket",
                "content": '{"ticket_id": 1}'
            }
        ]
    )

    second_payload = captured[1]

    parts = second_payload["contents"][1]["parts"]

    assert parts[0]["thoughtSignature"] == "sig-abc-123"


def test_openai_payload_drops_thought_signature():

    captured = {}

    def handler(request):

        captured["payload"] = json.loads(request.read())

        return openrouter_response({
            "model": "some/model",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "ok"
                    }
                }
            ],
            "usage": {}
        })

    client = build_client(
        "openrouter",
        httpx.MockTransport(handler)
    )

    client.chat(
        messages=[
            {"role": "user", "content": "status"},
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "get_ticket",
                            "arguments": '{"ticket_id": 1}'
                        },
                        "thought_signature": "sig-abc-123"
                    }
                ]
            }
        ]
    )

    tool_call = captured["payload"]["messages"][1]["tool_calls"][0]

    assert "thought_signature" not in tool_call
    assert tool_call["function"]["name"] == "get_ticket"
