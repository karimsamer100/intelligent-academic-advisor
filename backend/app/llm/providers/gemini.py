"""Optional Gemini adapter using Google's native REST ``generateContent`` API.

The adapter only translates the provider-neutral contract to Gemini's native
format and back.  It is selected with ``LLM_PROVIDER=gemini``; Ollama remains
the default.  The API key is sent only in the ``x-goog-api-key`` header and is
never logged or placed in an exception message.

Gemini-specific details handled here:

* the leading system message becomes ``systemInstruction``;
* assistant tool calls become ``functionCall`` parts and tool results become
  ``functionResponse`` parts (consecutive results are merged into one turn,
  which Gemini requires for parallel calls);
* ``thoughtSignature`` values returned with function calls are kept per call
  id and sent back on later rounds (required by thinking models);
* calls without a provider id get a local id so the orchestrator keeps it;
* 429/5xx are retried with bounded exponential backoff, and every provider
  instance (one advisor turn) has a hard generation cap.
"""

from __future__ import annotations

import json
import logging
import random
import re
import time
import uuid
from collections.abc import Callable
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from app.core.config import Settings, get_settings
from app.llm.contracts import (
    GenerationRequest,
    GenerationResponse,
    GenerationUsage,
    LLMMessage,
    MessageRole,
    ToolCall,
)
from app.llm.errors import (
    InvalidProviderResponseError,
    ProviderAuthenticationError,
    ProviderCallBudgetExceededError,
    ProviderConfigurationError,
    ProviderExecutionError,
    ProviderQuotaExceededError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    StructuredOutputValidationError,
)

logger = logging.getLogger(__name__)

StructuredT = TypeVar("StructuredT", bound=BaseModel)

_RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})
_MAX_BACKOFF_SECONDS = 30.0
_BASE_BACKOFF_SECONDS = 1.0
_LOCAL_ID_PREFIX = "gemini-local-"
# Documented placeholder for function calls Gemini did not produce itself
# (e.g. an id the orchestrator had to rename).  Only used as a fallback.
_SKIP_SIGNATURE = "skip_thought_signature_validator"
_FINISH_REASONS = {"STOP": "stop", "MAX_TOKENS": "length"}
_DURATION_FIELDS = [
    "total_duration_ns",
    "load_duration_ns",
    "prompt_eval_duration_ns",
    "eval_duration_ns",
]


class GeminiProvider:
    """Concrete provider for Gemini's native ``models/{model}:generateContent``."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        client: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._settings = settings or get_settings()
        api_key = self._settings.gemini_api_key
        if api_key is None or not api_key.get_secret_value().strip():
            raise ProviderConfigurationError
        self._api_key = api_key
        self._client = client or httpx.Client(
            timeout=self._settings.gemini_timeout_seconds
        )
        self._sleep = sleep
        self._clock = clock
        # call_id -> (provider-issued id?, thought signature or None)
        self._call_state: dict[str, tuple[bool, str | None]] = {}
        self._generation_count = 0
        self._totals = {"prompt_tokens": 0, "output_tokens": 0, "thoughts_tokens": 0}

    # ------------------------------------------------------------------ API
    def get_model_metadata(self) -> dict[str, Any]:
        """Report configured identity without spending quota."""

        return {
            "model_name": self._settings.gemini_model,
            "digest": None,
            "runtime_version": None,
            "unavailable": ["model_digest_unavailable", "runtime_version_unavailable"],
        }

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        return self._generate(request)

    def generate_structured(
        self,
        request: GenerationRequest,
        response_model: type[StructuredT],
    ) -> StructuredT:
        response = self._generate(
            request, response_schema=response_model.model_json_schema()
        )
        try:
            payload = json.loads(response.content or "")
        except (TypeError, ValueError) as exc:
            raise InvalidProviderResponseError from exc
        try:
            return response_model.model_validate(payload)
        except ValidationError as exc:
            raise StructuredOutputValidationError from exc

    # ------------------------------------------------------------ internals
    def _generate(
        self,
        request: GenerationRequest,
        *,
        response_schema: dict[str, Any] | None = None,
    ) -> GenerationResponse:
        if self._generation_count >= self._settings.gemini_max_calls_per_turn:
            logger.warning(
                "gemini call budget exhausted",
                extra={
                    "llm_provider": "gemini",
                    "max_calls_per_turn": self._settings.gemini_max_calls_per_turn,
                },
            )
            raise ProviderCallBudgetExceededError
        self._generation_count += 1

        body = json.dumps(
            self._build_payload(request, response_schema), ensure_ascii=False
        ).encode("utf-8")
        started = self._clock()
        response, attempts = self._post_with_retries(body, request.timeout_seconds)
        latency_ms = (self._clock() - started) * 1000

        try:
            payload = response.json()
        except ValueError as exc:
            raise InvalidProviderResponseError from exc
        result = self._parse_response(payload)
        self._log_usage(payload, latency_ms=latency_ms, attempts=attempts)
        return result

    @property
    def _url(self) -> str:
        base = self._settings.gemini_base_url.rstrip("/")
        return f"{base}/models/{self._settings.gemini_model}:generateContent"

    def _post_with_retries(
        self, body: bytes, timeout_seconds: float | None
    ) -> tuple[httpx.Response, int]:
        deadline = None if timeout_seconds is None else self._clock() + timeout_seconds
        headers = {
            "Content-Type": "application/json; charset=utf-8",
            "x-goog-api-key": self._api_key.get_secret_value(),
        }
        max_retries = self._settings.gemini_max_retries
        attempt = 0
        while True:
            attempt += 1
            timeout = self._settings.gemini_timeout_seconds
            if deadline is not None:
                remaining = deadline - self._clock()
                if remaining <= 0:
                    raise ProviderTimeoutError
                timeout = min(timeout, remaining)
            try:
                response = self._client.post(
                    self._url, content=body, headers=headers, timeout=timeout
                )
            except httpx.TimeoutException as exc:
                raise ProviderTimeoutError from exc
            except httpx.ConnectError as exc:
                raise ProviderUnavailableError from exc
            except httpx.HTTPError as exc:
                raise ProviderExecutionError from exc

            status = response.status_code
            if status < 400:
                return response, attempt

            error = _error_info(response)
            log_extra = {
                "llm_provider": "gemini",
                "llm_model": self._settings.gemini_model,
                "http_status": status,
                "error_status": error["status"],
                "error_reason": error["reason"],
                "error_message": error["message"][:300],
                "attempt": attempt,
            }
            if _is_auth_error(status, error):
                logger.error("gemini rejected the API key", extra=log_extra)
                raise ProviderAuthenticationError

            delay = _retry_delay(response, error, attempt)
            can_retry = (
                status in _RETRYABLE_STATUS
                and attempt <= max_retries
                and delay is not None
                and (deadline is None or self._clock() + delay < deadline)
            )
            if can_retry:
                logger.warning("gemini request retrying", extra={**log_extra, "retry_in_s": round(delay, 2)})
                self._sleep(delay)
                continue

            logger.error("gemini request failed", extra=log_extra)
            if status == 429:
                raise ProviderQuotaExceededError
            raise ProviderExecutionError

    # ---------------------------------------------------- request building
    def _build_payload(
        self,
        request: GenerationRequest,
        response_schema: dict[str, Any] | None,
    ) -> dict[str, Any]:
        system_texts: list[str] = []
        contents: list[dict[str, Any]] = []
        names_by_call_id: dict[str, str] = {}

        for message in request.messages:
            if message.role is MessageRole.SYSTEM:
                system_texts.append(message.content or "")
            elif message.role is MessageRole.USER:
                contents.append({"role": "user", "parts": [{"text": message.content}]})
            elif message.role is MessageRole.ASSISTANT:
                contents.append(self._model_content(message, names_by_call_id))
            else:
                part = self._function_response_part(message, names_by_call_id)
                previous = contents[-1] if contents else None
                if previous is not None and previous["role"] == "user" and all(
                    "functionResponse" in p for p in previous["parts"]
                ):
                    previous["parts"].append(part)
                else:
                    contents.append({"role": "user", "parts": [part]})

        if not contents:
            raise ProviderExecutionError

        generation_config: dict[str, Any] = {
            "temperature": (
                request.temperature
                if request.temperature is not None
                else self._settings.gemini_temperature
            ),
        }
        if request.max_tokens is not None:
            generation_config["maxOutputTokens"] = request.max_tokens
        if response_schema is not None:
            generation_config["responseMimeType"] = "application/json"
            generation_config["responseJsonSchema"] = response_schema
        # request.thinking is intentionally not mapped: thinking cannot be
        # disabled on every Gemini model, and a wrong value is a hard 400.

        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": generation_config,
        }
        if system_texts:
            payload["systemInstruction"] = {
                "parts": [{"text": "\n\n".join(system_texts)}]
            }
        if request.tools:
            payload["tools"] = [
                {
                    "functionDeclarations": [
                        {
                            "name": tool.name,
                            "description": tool.description,
                            "parametersJsonSchema": tool.input_schema,
                        }
                        for tool in request.tools
                    ]
                }
            ]
        return payload

    def _model_content(
        self, message: LLMMessage, names_by_call_id: dict[str, str]
    ) -> dict[str, Any]:
        parts: list[dict[str, Any]] = []
        if message.content:
            parts.append({"text": message.content})
        for index, call in enumerate(message.tool_calls):
            function_call: dict[str, Any] = {"name": call.name, "args": call.arguments}
            part: dict[str, Any] = {"functionCall": function_call}
            state = self._call_state.get(call.call_id or "")
            if state is not None:
                provider_issued, signature = state
                if provider_issued:
                    function_call["id"] = call.call_id
                if signature:
                    part["thoughtSignature"] = signature
            elif index == 0:
                logger.warning(
                    "gemini function call has no stored thought signature",
                    extra={"llm_provider": "gemini", "tool_name": call.name},
                )
                part["thoughtSignature"] = _SKIP_SIGNATURE
            if call.call_id:
                names_by_call_id[call.call_id] = call.name
            parts.append(part)
        return {"role": "model", "parts": parts}

    def _function_response_part(
        self, message: LLMMessage, names_by_call_id: dict[str, str]
    ) -> dict[str, Any]:
        name = message.tool_name or names_by_call_id.get(message.tool_call_id or "")
        if not name:
            raise InvalidProviderResponseError
        function_response: dict[str, Any] = {
            "name": name,
            "response": _tool_response_object(message.content or ""),
        }
        state = self._call_state.get(message.tool_call_id or "")
        if state is not None and state[0]:
            function_response["id"] = message.tool_call_id
        return {"functionResponse": function_response}

    # --------------------------------------------------- response parsing
    def _parse_response(self, payload: object) -> GenerationResponse:
        try:
            if not isinstance(payload, dict):
                raise TypeError
            candidates = payload.get("candidates")
            if not isinstance(candidates, list) or not candidates:
                feedback = payload.get("promptFeedback") or {}
                logger.warning(
                    "gemini returned no candidates",
                    extra={
                        "llm_provider": "gemini",
                        "block_reason": feedback.get("blockReason")
                        if isinstance(feedback, dict)
                        else None,
                    },
                )
                raise ValueError("no candidates")
            candidate = candidates[0]
            if not isinstance(candidate, dict):
                raise TypeError
            content = candidate.get("content") or {}
            if not isinstance(content, dict):
                raise TypeError
            parts = content.get("parts") or []
            if not isinstance(parts, list):
                raise TypeError

            texts: list[str] = []
            tool_calls: list[ToolCall] = []
            for part in parts:
                if not isinstance(part, dict):
                    raise TypeError
                if part.get("thought") is True:
                    continue
                function_call = part.get("functionCall")
                if function_call is not None:
                    tool_calls.append(
                        self._parse_function_call(
                            function_call, part.get("thoughtSignature")
                        )
                    )
                elif isinstance(part.get("text"), str):
                    texts.append(part["text"])

            raw_finish = candidate.get("finishReason")
            finish_reason = (
                _FINISH_REASONS.get(raw_finish, raw_finish.lower())
                if isinstance(raw_finish, str) and raw_finish
                else None
            )
            text = "".join(texts)
            if not text.strip() and not tool_calls:
                logger.warning(
                    "gemini returned an empty candidate",
                    extra={"llm_provider": "gemini", "finish_reason": raw_finish},
                )
            model_version = payload.get("modelVersion")
            return GenerationResponse(
                content=text if text.strip() else None,
                tool_calls=tool_calls,
                finish_reason=finish_reason,
                model=model_version
                if isinstance(model_version, str) and model_version
                else self._settings.gemini_model,
                usage=_parse_usage(payload.get("usageMetadata")),
            )
        except (TypeError, ValueError, ValidationError) as exc:
            raise InvalidProviderResponseError from exc

    def _parse_function_call(self, raw: object, signature: object) -> ToolCall:
        if not isinstance(raw, dict):
            raise TypeError
        name = raw.get("name")
        arguments = raw.get("args", {})
        if arguments is None:
            arguments = {}
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments) if arguments.strip() else {}
            except ValueError:
                logger.warning(
                    "gemini returned malformed function arguments",
                    extra={"llm_provider": "gemini", "tool_name": name},
                )
                raise
        if not isinstance(arguments, dict):
            logger.warning(
                "gemini returned non-object function arguments",
                extra={"llm_provider": "gemini", "tool_name": name},
            )
            raise TypeError

        raw_id = raw.get("id")
        provider_issued = isinstance(raw_id, str) and bool(raw_id.strip())
        call_id = raw_id.strip() if provider_issued else (
            f"{_LOCAL_ID_PREFIX}{uuid.uuid4().hex[:12]}"
        )
        self._call_state[call_id] = (
            provider_issued,
            signature if isinstance(signature, str) and signature else None,
        )
        return ToolCall(call_id=call_id, name=name, arguments=arguments)

    def _log_usage(self, payload: object, *, latency_ms: float, attempts: int) -> None:
        usage = payload.get("usageMetadata") if isinstance(payload, dict) else None
        usage = usage if isinstance(usage, dict) else {}

        def count(key: str) -> int:
            value = usage.get(key)
            return value if isinstance(value, int) and not isinstance(value, bool) else 0

        prompt = count("promptTokenCount")
        output = count("candidatesTokenCount")
        thoughts = count("thoughtsTokenCount")
        self._totals["prompt_tokens"] += prompt
        self._totals["output_tokens"] += output
        self._totals["thoughts_tokens"] += thoughts
        logger.info(
            "llm generation",
            extra={
                "llm_provider": "gemini",
                "llm_model": self._settings.gemini_model,
                "latency_ms": round(latency_ms, 1),
                "attempts": attempts,
                "generation_index": self._generation_count,
                "prompt_tokens": prompt,
                "output_tokens": output,
                "thoughts_tokens": thoughts,
                "total_tokens": count("totalTokenCount"),
                "turn_prompt_tokens": self._totals["prompt_tokens"],
                "turn_output_tokens": self._totals["output_tokens"],
                "turn_thoughts_tokens": self._totals["thoughts_tokens"],
            },
        )


__all__ = ["GeminiProvider"]


def _tool_response_object(content: str) -> dict[str, Any]:
    """Gemini requires ``functionResponse.response`` to be a JSON object."""

    try:
        parsed = json.loads(content)
    except ValueError:
        return {"content": content}
    return parsed if isinstance(parsed, dict) else {"result": parsed}


def _error_info(response: httpx.Response) -> dict[str, str]:
    status = reason = message = ""
    try:
        error = response.json().get("error", {})
        status = str(error.get("status") or "")
        message = str(error.get("message") or "")
        for detail in error.get("details") or []:
            if isinstance(detail, dict) and detail.get("reason"):
                reason = str(detail["reason"])
                break
    except (ValueError, AttributeError, TypeError):
        pass
    return {"status": status, "reason": reason, "message": message}


def _is_auth_error(status: int, error: dict[str, str]) -> bool:
    if status in {401, 403}:
        return True
    return status == 400 and (
        error["reason"] == "API_KEY_INVALID"
        or "api key not valid" in error["message"].lower()
    )


def _retry_delay(
    response: httpx.Response, error: dict[str, str], attempt: int
) -> float | None:
    """Return the backoff delay, or ``None`` when retrying cannot help."""

    if response.status_code == 429 and "perday" in error["message"].replace(" ", "").lower():
        return None  # daily quota: retrying only wastes time
    hinted: float | None = None
    retry_after = response.headers.get("retry-after")
    if retry_after:
        try:
            hinted = float(retry_after)
        except ValueError:
            hinted = None
    if hinted is None:
        try:
            for detail in response.json().get("error", {}).get("details") or []:
                delay = isinstance(detail, dict) and detail.get("retryDelay")
                if isinstance(delay, str):
                    match = re.fullmatch(r"\s*([\d.]+)s\s*", delay)
                    if match:
                        hinted = float(match.group(1))
                        break
        except (ValueError, AttributeError, TypeError):
            pass
    if hinted is not None:
        return hinted if hinted <= _MAX_BACKOFF_SECONDS else None
    backoff = _BASE_BACKOFF_SECONDS * (2 ** (attempt - 1))
    return min(_MAX_BACKOFF_SECONDS, backoff) + random.uniform(0, 0.25 * backoff)


def _parse_usage(raw: object) -> GenerationUsage | None:
    if not isinstance(raw, dict):
        return None
    mapping = {
        "promptTokenCount": "prompt_tokens",
        "cachedContentTokenCount": "prompt_cached_tokens",
        "candidatesTokenCount": "output_tokens",
    }
    values: dict[str, int] = {}
    unavailable: list[str] = []
    invalid: list[str] = []
    for source, target in mapping.items():
        value = raw.get(source)
        if value is None:
            unavailable.append(target)
        elif isinstance(value, bool) or not isinstance(value, int) or value < 0:
            unavailable.append(target)
            invalid.append(target)
        else:
            values[target] = value
    # Gemini reports no provider-side durations; latency is logged instead.
    return GenerationUsage(
        **values,
        unavailable_fields=unavailable + _DURATION_FIELDS,
        invalid_fields=invalid,
    )
