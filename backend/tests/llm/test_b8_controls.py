from __future__ import annotations

import json
from typing import Any

import httpx

from app.core.config import Settings
from app.llm.contracts import GenerationRequest, LLMMessage, MessageRole, ThinkingPolicy
from app.llm.providers.ollama import OllamaProvider


def _settings() -> Settings:
    return Settings(
        _env_file=None,
        llm_base_url="http://ollama.test",
        llm_model="qwen-test",
        llm_timeout_seconds=20,
        llm_num_ctx=8192,
    )


def test_ollama_maps_optional_thinking_and_request_timeout_without_changing_defaults() -> (
    None
):
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "qwen-test",
                "done_reason": "stop",
                "message": {"role": "assistant", "content": "ok"},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        provider = OllamaProvider(settings=_settings(), client=client)
        provider.generate(
            GenerationRequest(
                messages=[LLMMessage(role=MessageRole.USER, content="hello")],
                max_tokens=128,
                timeout_seconds=1.25,
                thinking=False,
            )
        )

    assert captured["payload"]["options"]["num_predict"] == 128
    assert captured["payload"]["think"] is False


def test_model_default_thinking_is_omitted_from_normal_ollama_payload() -> None:
    captured: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "model": "qwen-test",
                "done_reason": "stop",
                "message": {"role": "assistant", "content": "ok"},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        OllamaProvider(settings=_settings(), client=client).generate(
            GenerationRequest(
                messages=[LLMMessage(role=MessageRole.USER, content="hello")],
                thinking=None,
            )
        )

    assert "think" not in captured["payload"]
    assert ThinkingPolicy.MODEL_DEFAULT.value == "model-default"


def test_ollama_uses_remaining_timeout_only_when_it_is_tighter_than_client_cap() -> (
    None
):
    class RecordingClient:
        def __init__(self) -> None:
            self.timeouts: list[object] = []

        def post(self, _url: str, **kwargs: Any) -> httpx.Response:
            self.timeouts.append(kwargs.get("timeout", "client-default"))
            return httpx.Response(
                200,
                request=httpx.Request("POST", "http://ollama.test/api/chat"),
                json={
                    "model": "qwen-test",
                    "done_reason": "stop",
                    "message": {"role": "assistant", "content": "ok"},
                },
            )

    client = RecordingClient()
    provider = OllamaProvider(settings=_settings(), client=client)  # type: ignore[arg-type]
    message = [LLMMessage(role=MessageRole.USER, content="hello")]

    provider.generate(GenerationRequest(messages=message, timeout_seconds=1.25))
    provider.generate(GenerationRequest(messages=message, timeout_seconds=40.0))

    assert client.timeouts == [1.25, "client-default"]
