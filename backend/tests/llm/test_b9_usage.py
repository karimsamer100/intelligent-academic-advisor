from __future__ import annotations

import json
from contextlib import contextmanager
from collections.abc import Callable, Iterator
from typing import Any

import httpx

from app.core.config import Settings
from app.llm.contracts import (
    GenerationRequest,
    GenerationResponse,
    LLMMessage,
    MessageRole,
    ToolCall,
)
from app.llm.providers.ollama import OllamaProvider


def _settings(**overrides: Any) -> Settings:
    values = {
        "llm_base_url": "http://ollama.test/",
        "llm_model": "qwen-test",
        "llm_timeout_seconds": 3.5,
        "llm_num_ctx": 8192,
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@contextmanager
def _provider(
    handler: Callable[[httpx.Request], httpx.Response],
) -> Iterator[OllamaProvider]:
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        yield OllamaProvider(settings=_settings(), client=client)


def _request() -> GenerationRequest:
    return GenerationRequest(
        messages=[LLMMessage(role=MessageRole.USER, content="Hello")]
    )


def test_ollama_usage_maps_complete_counts_and_nanosecond_durations() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "qwen-test",
                "done_reason": "stop",
                "message": {"role": "assistant", "content": "Hi"},
                "total_duration": 1_000_000_000,
                "load_duration": 200_000_000,
                "prompt_eval_count": 42,
                "prompt_eval_cached_count": 7,
                "prompt_eval_duration": 300_000_000,
                "eval_count": 19,
                "eval_duration": 500_000_000,
            },
        )

    with _provider(handler) as provider:
        response = provider.generate(_request())

    assert response.content == "Hi"
    assert response.usage is not None
    assert response.usage.prompt_tokens == 42
    assert response.usage.prompt_cached_tokens == 7
    assert response.usage.output_tokens == 19
    assert response.usage.total_duration_ns == 1_000_000_000
    assert response.usage.load_duration_ns == 200_000_000
    assert response.usage.prompt_eval_duration_ns == 300_000_000
    assert response.usage.eval_duration_ns == 500_000_000
    assert response.usage.duration_unit == "nanoseconds"
    assert response.usage.source == "provider"
    assert response.usage.invalid_fields == []


def test_missing_ollama_usage_remains_unavailable() -> None:
    with _provider(
        lambda _: httpx.Response(
            200,
            json={
                "model": "qwen-test",
                "done_reason": "stop",
                "message": {"role": "assistant", "content": "Hi"},
            },
        )
    ) as provider:
        response = provider.generate(_request())

    assert response.usage is None


def test_invalid_usage_fields_are_dropped_without_losing_generation() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "qwen-test",
                "done_reason": "stop",
                "message": {"role": "assistant", "content": "Still valid"},
                "prompt_eval_count": -1,
                "eval_count": "unknown",
                "total_duration": 1.5,
                "load_duration": True,
                "prompt_eval_duration": 100,
            },
        )

    with _provider(handler) as provider:
        response = provider.generate(_request())

    assert response.content == "Still valid"
    assert response.usage is not None
    assert response.usage.prompt_tokens is None
    assert response.usage.output_tokens is None
    assert response.usage.total_duration_ns is None
    assert response.usage.load_duration_ns is None
    assert response.usage.prompt_eval_duration_ns == 100
    assert set(response.usage.invalid_fields) == {
        "prompt_tokens",
        "output_tokens",
        "total_duration_ns",
        "load_duration_ns",
    }
    assert "prompt_tokens" in response.usage.unavailable_fields


def test_tool_call_generation_preserves_usage_metadata() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "qwen-test",
                "done_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "call-1",
                            "function": {
                                "name": "search_documents",
                                "arguments": {"query": "rules"},
                            },
                        }
                    ],
                },
                "prompt_eval_count": 80,
                "eval_count": 12,
                "eval_duration": 12_000_000,
            },
        )

    with _provider(handler) as provider:
        response = provider.generate(_request())

    assert response.tool_calls == [
        ToolCall(
            call_id="call-1",
            name="search_documents",
            arguments={"query": "rules"},
        )
    ]
    assert response.usage is not None
    assert response.usage.prompt_tokens == 80
    assert response.usage.output_tokens == 12
    assert response.usage.eval_duration_ns == 12_000_000


def test_generation_response_without_usage_remains_backward_compatible() -> None:
    response = GenerationResponse(content=json.dumps({"answer": "ok"}))

    assert response.usage is None
