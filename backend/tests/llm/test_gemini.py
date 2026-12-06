"""GeminiProvider tests against a mocked native ``generateContent`` HTTP layer."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from pydantic import BaseModel, ValidationError

from app.core.config import Settings
from app.llm.contracts import (
    GenerationRequest,
    LLMMessage,
    MessageRole,
    ToolCall,
    ToolDefinition,
)
from app.llm.errors import (
    InvalidProviderResponseError,
    ProviderAuthenticationError,
    ProviderCallBudgetExceededError,
    ProviderConfigurationError,
    ProviderExecutionError,
    ProviderQuotaExceededError,
    ProviderTimeoutError,
)
from app.llm.providers import build_llm_provider
from app.llm.providers.gemini import GeminiProvider
from app.llm.providers.ollama import OllamaProvider

API_KEY = "test-key-not-real-123"
TOOL = ToolDefinition(
    name="check_course_eligibility",
    description="Check eligibility.",
    input_schema={
        "type": "object",
        "properties": {"course_code": {"type": "string"}},
        "required": ["course_code"],
        "additionalProperties": False,
    },
)


@pytest.fixture(autouse=True)
def _isolate_provider_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "LLM_PROVIDER", "GEMINI_API_KEY", "GEMINI_MODEL", "GEMINI_BASE_URL",
        "GEMINI_TIMEOUT_SECONDS", "GEMINI_TEMPERATURE", "GEMINI_MAX_RETRIES",
        "GEMINI_MAX_CALLS_PER_TURN",
    ):  # fmt: skip
        monkeypatch.delenv(key, raising=False)


def _settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "llm_provider": "gemini",
        "gemini_api_key": API_KEY,
        "gemini_model": "gemini-test",
        "gemini_base_url": "https://gemini.test/v1beta",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


class Recorder:
    """Serve queued responses and record every request body/header."""

    def __init__(self, responses: list[httpx.Response | Exception]) -> None:
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    def body(self, index: int = -1) -> dict[str, Any]:
        return json.loads(self.requests[index].content.decode("utf-8"))


def _provider(
    responses: list[httpx.Response | Exception],
    *,
    sleeps: list[float] | None = None,
    **settings: Any,
) -> tuple[GeminiProvider, Recorder]:
    recorder = Recorder(responses)
    client = httpx.Client(transport=httpx.MockTransport(recorder))
    sleep: Callable[[float], None] = (
        sleeps.append if sleeps is not None else (lambda _s: None)
    )
    return GeminiProvider(_settings(**settings), client=client, sleep=sleep), recorder


def _ok(parts: list[dict[str, Any]], *, finish: str = "STOP", usage: bool = True) -> httpx.Response:
    payload: dict[str, Any] = {
        "candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": finish}],
        "modelVersion": "gemini-test-001",
    }
    if usage:
        payload["usageMetadata"] = {
            "promptTokenCount": 120,
            "candidatesTokenCount": 15,
            "thoughtsTokenCount": 30,
            "totalTokenCount": 165,
        }
    return httpx.Response(200, json=payload)


def _error(status: int, *, gstatus: str = "", message: str = "", reason: str = "", headers: dict[str, str] | None = None, details: list[dict[str, Any]] | None = None) -> httpx.Response:
    error_details = list(details or [])
    if reason:
        error_details.append({"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": reason})
    return httpx.Response(
        status,
        json={"error": {"code": status, "status": gstatus, "message": message, "details": error_details}},
        headers=headers,
    )


def _request(*messages: LLMMessage, tools: bool = True, **kwargs: Any) -> GenerationRequest:
    base = [
        LLMMessage(role=MessageRole.SYSTEM, content="You are an academic advisor."),
        LLMMessage(role=MessageRole.USER, content="Can I take CS301?"),
    ]
    return GenerationRequest(messages=base + list(messages), tools=[TOOL] if tools else [], **kwargs)


# --------------------------------------------------------------- answers
def test_plain_answer_maps_text_usage_and_request_shape() -> None:
    provider, recorder = _provider([_ok([{"text": "Yes, "}, {"text": "you can."}])])

    response = provider.generate(_request(tools=False))

    assert response.content == "Yes, you can."
    assert response.tool_calls == []
    assert response.finish_reason == "stop"
    assert response.model == "gemini-test-001"
    assert response.usage is not None
    assert response.usage.prompt_tokens == 120
    assert response.usage.output_tokens == 15
    assert "total_duration_ns" in response.usage.unavailable_fields

    sent = recorder.requests[0]
    assert str(sent.url) == "https://gemini.test/v1beta/models/gemini-test:generateContent"
    assert sent.headers["x-goog-api-key"] == API_KEY
    assert API_KEY not in str(sent.url)
    body = recorder.body()
    assert body["systemInstruction"] == {"parts": [{"text": "You are an academic advisor."}]}
    assert body["contents"] == [{"role": "user", "parts": [{"text": "Can I take CS301?"}]}]
    assert body["generationConfig"]["temperature"] == 0.0
    assert "tools" not in body


def test_thought_parts_are_not_returned_as_answer_text() -> None:
    provider, _ = _provider([_ok([{"text": "secret plan", "thought": True}, {"text": "Answer."}])])
    assert provider.generate(_request(tools=False)).content == "Answer."


def test_max_tokens_finish_reason_maps_to_length() -> None:
    provider, recorder = _provider([_ok([{"text": "partial"}], finish="MAX_TOKENS")])
    response = provider.generate(_request(tools=False, max_tokens=50, temperature=0.3))
    assert response.finish_reason == "length"
    assert recorder.body()["generationConfig"] == {"temperature": 0.3, "maxOutputTokens": 50}


def test_arabic_text_round_trips_as_utf8() -> None:
    arabic = "هل يمكنني التسجيل في مقرر CS301؟"
    provider, recorder = _provider([_ok([{"text": "نعم، يمكنك ذلك."}])])
    response = provider.generate(
        GenerationRequest(messages=[LLMMessage(role=MessageRole.USER, content=arabic)])
    )
    assert response.content == "نعم، يمكنك ذلك."
    assert arabic.encode("utf-8") in recorder.requests[0].content
    assert recorder.body()["contents"][0]["parts"][0]["text"] == arabic


# ------------------------------------------------------------ tool calls
def test_single_tool_call_with_tools_declared_as_json_schema() -> None:
    provider, recorder = _provider(
        [_ok([{"functionCall": {"id": "fc-1", "name": "check_course_eligibility", "args": {"course_code": "CS301"}}}])]
    )

    response = provider.generate(_request())

    assert response.content is None
    assert response.tool_calls == [
        ToolCall(call_id="fc-1", name="check_course_eligibility", arguments={"course_code": "CS301"})
    ]
    declaration = recorder.body()["tools"][0]["functionDeclarations"][0]
    assert declaration["name"] == "check_course_eligibility"
    assert declaration["parametersJsonSchema"] == TOOL.input_schema


def test_missing_call_id_gets_stable_local_id() -> None:
    provider, _ = _provider(
        [_ok([{"functionCall": {"name": "check_course_eligibility", "args": {"course_code": "CS301"}}}])]
    )
    call = provider.generate(_request()).tool_calls[0]
    assert call.call_id and call.call_id.startswith("gemini-local-")


def test_args_as_json_string_are_parsed() -> None:
    provider, _ = _provider(
        [_ok([{"functionCall": {"name": "check_course_eligibility", "args": '{"course_code": "CS301"}'}}])]
    )
    assert provider.generate(_request()).tool_calls[0].arguments == {"course_code": "CS301"}


@pytest.mark.parametrize("bad_args", ['{"course_code": ', "[1, 2]", 42])
def test_malformed_args_raise_invalid_response(bad_args: object) -> None:
    provider, _ = _provider(
        [_ok([{"functionCall": {"name": "check_course_eligibility", "args": bad_args}}])]
    )
    with pytest.raises(InvalidProviderResponseError):
        provider.generate(_request())


def test_empty_candidate_raises_invalid_response() -> None:
    provider, _ = _provider([_ok([], finish="MALFORMED_FUNCTION_CALL")])
    with pytest.raises(InvalidProviderResponseError):
        provider.generate(_request())


def test_tool_call_then_final_answer_round_trip() -> None:
    """Second request echoes functionCall + thoughtSignature and functionResponse."""

    provider, recorder = _provider(
        [
            _ok(
                [
                    {"text": "Let me check."},
                    {
                        "functionCall": {"id": "fc-1", "name": "check_course_eligibility", "args": {"course_code": "CS301"}},
                        "thoughtSignature": "sig-abc",
                    },
                ]
            ),
            _ok([{"text": "You are eligible for CS301."}]),
        ]
    )

    first = provider.generate(_request())
    call = first.tool_calls[0]
    second = provider.generate(
        _request(
            LLMMessage(role=MessageRole.ASSISTANT, content=first.content, tool_calls=[call]),
            LLMMessage(
                role=MessageRole.TOOL,
                content=json.dumps({"eligible": True, "course_code": "CS301"}),
                tool_call_id=call.call_id,
                tool_name=call.name,
            ),
        )
    )

    assert second.content == "You are eligible for CS301."
    contents = recorder.body(1)["contents"]
    assert contents[1] == {
        "role": "model",
        "parts": [
            {"text": "Let me check."},
            {
                "functionCall": {"name": "check_course_eligibility", "args": {"course_code": "CS301"}, "id": "fc-1"},
                "thoughtSignature": "sig-abc",
            },
        ],
    }
    assert contents[2] == {
        "role": "user",
        "parts": [
            {
                "functionResponse": {
                    "name": "check_course_eligibility",
                    "response": {"eligible": True, "course_code": "CS301"},
                    "id": "fc-1",
                }
            }
        ],
    }


def test_multiple_tool_calls_and_results_are_grouped_per_turn() -> None:
    provider, recorder = _provider(
        [
            _ok(
                [
                    {"functionCall": {"name": "check_course_eligibility", "args": {"course_code": "CS301"}}, "thoughtSignature": "sig-1"},
                    {"functionCall": {"name": "check_course_eligibility", "args": {"course_code": "CS302"}}},
                ]
            ),
            _ok([{"text": "Both checked."}]),
        ]
    )
    first = provider.generate(_request())
    assert [c.arguments["course_code"] for c in first.tool_calls] == ["CS301", "CS302"]
    assert first.tool_calls[0].call_id != first.tool_calls[1].call_id

    tool_messages = [
        LLMMessage(role=MessageRole.TOOL, content="plain text result", tool_call_id=c.call_id, tool_name=c.name)
        for c in first.tool_calls
    ]
    provider.generate(
        _request(LLMMessage(role=MessageRole.ASSISTANT, tool_calls=first.tool_calls), *tool_messages)
    )

    contents = recorder.body(1)["contents"]
    assert len(contents) == 3
    model_parts = contents[1]["parts"]
    assert model_parts[0]["thoughtSignature"] == "sig-1"
    assert "thoughtSignature" not in model_parts[1]
    assert all("id" not in p["functionCall"] for p in model_parts)  # local ids are not sent
    responses = contents[2]["parts"]
    assert [p["functionResponse"]["response"] for p in responses] == [
        {"content": "plain text result"},
        {"content": "plain text result"},
    ]


def test_unknown_call_id_gets_skip_signature_placeholder() -> None:
    provider, recorder = _provider([_ok([{"text": "ok"}])])
    call = ToolCall(call_id="call-1-1", name="check_course_eligibility", arguments={"course_code": "CS301"})
    provider.generate(
        _request(
            LLMMessage(role=MessageRole.ASSISTANT, tool_calls=[call]),
            LLMMessage(role=MessageRole.TOOL, content="{}", tool_call_id="call-1-1", tool_name=call.name),
        )
    )
    part = recorder.body()["contents"][1]["parts"][0]
    assert part["thoughtSignature"] == "skip_thought_signature_validator"


def test_structured_output_uses_response_json_schema() -> None:
    class Plan(BaseModel):
        course: str

    provider, recorder = _provider([_ok([{"text": '{"course": "CS301"}'}])])
    result = provider.generate_structured(_request(tools=False), Plan)
    assert result == Plan(course="CS301")
    config = recorder.body()["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["responseJsonSchema"]["properties"]["course"]["type"] == "string"


# ----------------------------------------------------- errors and retries
def test_429_is_retried_with_backoff_then_succeeds() -> None:
    sleeps: list[float] = []
    provider, recorder = _provider(
        [
            _error(429, gstatus="RESOURCE_EXHAUSTED", message="Rate limit"),
            _error(503, gstatus="UNAVAILABLE", message="overloaded"),
            _ok([{"text": "done"}]),
        ],
        sleeps=sleeps,
    )
    assert provider.generate(_request(tools=False)).content == "done"
    assert len(recorder.requests) == 3
    assert len(sleeps) == 2 and sleeps[1] > sleeps[0] > 0


def test_retry_delay_hint_from_google_error_details_is_honored() -> None:
    sleeps: list[float] = []
    provider, _ = _provider(
        [
            _error(429, gstatus="RESOURCE_EXHAUSTED", details=[{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "7s"}]),
            _ok([{"text": "done"}]),
        ],
        sleeps=sleeps,
    )
    provider.generate(_request(tools=False))
    assert sleeps == [7.0]


def test_429_after_bounded_retries_raises_quota_error() -> None:
    provider, recorder = _provider(
        [_error(429, gstatus="RESOURCE_EXHAUSTED", message="Rate limit")] * 3,
        gemini_max_retries=2,
    )
    with pytest.raises(ProviderQuotaExceededError):
        provider.generate(_request(tools=False))
    assert len(recorder.requests) == 3


def test_daily_quota_is_not_retried() -> None:
    provider, recorder = _provider(
        [_error(429, gstatus="RESOURCE_EXHAUSTED", message="Quota exceeded for GenerateRequestsPerDayPerProjectPerModel-FreeTier")]
    )
    with pytest.raises(ProviderQuotaExceededError):
        provider.generate(_request(tools=False))
    assert len(recorder.requests) == 1


def test_500_after_retries_raises_execution_error() -> None:
    provider, _ = _provider([_error(500)] * 2, gemini_max_retries=1)
    with pytest.raises(ProviderExecutionError) as excinfo:
        provider.generate(_request(tools=False))
    assert not isinstance(excinfo.value, ProviderQuotaExceededError)


@pytest.mark.parametrize(
    "response",
    [
        _error(400, gstatus="INVALID_ARGUMENT", message="API key not valid. Please pass a valid API key.", reason="API_KEY_INVALID"),
        _error(403, gstatus="PERMISSION_DENIED", message="Permission denied"),
    ],
)
def test_auth_failure_is_not_retried_and_never_leaks_key(
    response: httpx.Response, caplog: pytest.LogCaptureFixture
) -> None:
    provider, recorder = _provider([response])
    with caplog.at_level(logging.DEBUG), pytest.raises(ProviderAuthenticationError) as excinfo:
        provider.generate(_request(tools=False))
    assert len(recorder.requests) == 1
    assert API_KEY not in str(excinfo.value)
    assert API_KEY not in caplog.text
    for record in caplog.records:
        assert API_KEY not in json.dumps(record.__dict__, default=str)


def test_plain_400_is_execution_error_not_auth() -> None:
    provider, _ = _provider([_error(400, gstatus="INVALID_ARGUMENT", message="Invalid schema")])
    with pytest.raises(ProviderExecutionError) as excinfo:
        provider.generate(_request())
    assert not isinstance(excinfo.value, ProviderAuthenticationError)


def test_timeout_raises_timeout_error() -> None:
    provider, _ = _provider([httpx.ReadTimeout("slow")])
    with pytest.raises(ProviderTimeoutError):
        provider.generate(_request(tools=False))


def test_per_request_timeout_bounds_http_timeout() -> None:
    provider, recorder = _provider([_ok([{"text": "ok"}])])
    provider.generate(_request(tools=False, timeout_seconds=5))
    assert recorder.requests[0].extensions["timeout"]["read"] <= 5


def test_hard_call_cap_per_turn_stops_before_network() -> None:
    provider, recorder = _provider([_ok([{"text": "ok"}])] * 2, gemini_max_calls_per_turn=2)
    provider.generate(_request(tools=False))
    provider.generate(_request(tools=False))
    with pytest.raises(ProviderCallBudgetExceededError):
        provider.generate(_request(tools=False))
    assert len(recorder.requests) == 2


def test_usage_is_logged_per_generation(caplog: pytest.LogCaptureFixture) -> None:
    provider, _ = _provider([_ok([{"text": "a"}]), _ok([{"text": "b"}])])
    with caplog.at_level(logging.INFO, logger="app.llm.providers.gemini"):
        provider.generate(_request(tools=False))
        provider.generate(_request(tools=False))
    records = [r for r in caplog.records if r.getMessage() == "llm generation"]
    assert len(records) == 2
    last = records[-1]
    assert last.llm_provider == "gemini"
    assert last.llm_model == "gemini-test"
    assert last.prompt_tokens == 120 and last.output_tokens == 15
    assert last.turn_prompt_tokens == 240 and last.turn_thoughts_tokens == 60
    assert last.latency_ms >= 0


# -------------------------------------------------- configuration / wiring
def test_gemini_without_key_is_a_clear_settings_error() -> None:
    with pytest.raises(ValidationError, match="GEMINI_API_KEY is empty"):
        Settings(_env_file=None, llm_provider="gemini", gemini_api_key="  ")


def test_provider_refuses_settings_without_key() -> None:
    settings = Settings(_env_file=None)  # ollama default, no key
    with pytest.raises(ProviderConfigurationError):
        GeminiProvider(settings, client=httpx.Client())


def test_secret_key_is_masked_in_settings_repr() -> None:
    settings = _settings()
    assert API_KEY not in repr(settings)
    assert API_KEY not in str(settings.model_dump())


def test_factory_defaults_to_ollama_and_selects_gemini() -> None:
    client = httpx.Client()
    assert isinstance(build_llm_provider(Settings(_env_file=None), client=client), OllamaProvider)
    assert isinstance(build_llm_provider(_settings(), client=client), GeminiProvider)
