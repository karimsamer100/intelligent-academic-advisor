"""Ollama's native HTTP adapter for the provider-neutral LLM contract."""

from __future__ import annotations

import json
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
    ProviderExecutionError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    StructuredOutputValidationError,
)

StructuredT = TypeVar("StructuredT", bound=BaseModel)


class OllamaProvider:
    """Concrete provider for Ollama's non-streaming ``/api/chat`` endpoint."""

    def __init__(
        self,
        settings: Settings | None = None,
        *,
        client: httpx.Client | None = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._client = client or httpx.Client(
            timeout=self._settings.llm_timeout_seconds
        )

    def get_model_metadata(self) -> dict[str, Any]:
        """Read optional Ollama identity metadata without generating text.

        This hook is intentionally additive and is used by the explicit live
        evaluator.  Metadata outages are represented as bounded availability
        reasons so they never block ordinary application generation.
        """

        unavailable: list[str] = []
        model_name: str | None = None
        digest: str | None = None
        runtime_version: str | None = None

        try:
            response = self._client.post(
                f"{self._settings.llm_base_url.rstrip('/')}/api/show",
                json={"name": self._settings.llm_model},
            )
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError
            for key in ("model", "name"):
                value = payload.get(key)
                if isinstance(value, str) and value.strip():
                    model_name = value.strip()
                    break
            raw_digest = payload.get("digest")
            if isinstance(raw_digest, str) and raw_digest.strip():
                digest = raw_digest.strip()
        except (httpx.HTTPError, TypeError, ValueError):
            unavailable.append("model_metadata_endpoint_unavailable")

        try:
            response = self._client.get(
                f"{self._settings.llm_base_url.rstrip('/')}/api/version"
            )
            response.raise_for_status()
            payload = response.json()
            if isinstance(payload, dict):
                raw_version = payload.get("version")
                if isinstance(raw_version, str) and raw_version.strip():
                    runtime_version = raw_version.strip()
                else:
                    unavailable.append("runtime_version_unavailable")
            else:
                unavailable.append("runtime_version_unavailable")
        except (httpx.HTTPError, TypeError, ValueError):
            unavailable.append("runtime_version_endpoint_unavailable")

        if model_name is None:
            unavailable.append("model_name_unavailable")
        if digest is None:
            unavailable.append("model_digest_unavailable")
        return {
            "model_name": model_name,
            "digest": digest,
            "runtime_version": runtime_version,
            "unavailable": list(dict.fromkeys(unavailable)),
        }

    def generate(self, request: GenerationRequest) -> GenerationResponse:
        """Generate one response and translate provider failures safely."""

        return self._generate_response(request)

    def generate_structured(
        self,
        request: GenerationRequest,
        response_model: type[StructuredT],
    ) -> StructuredT:
        """Generate JSON using Ollama's schema format and validate it."""

        response = self._generate_response(
            request,
            response_format=response_model.model_json_schema(),
            think=False,
        )

        try:
            structured_payload = json.loads(response.content or "")
        except (TypeError, ValueError) as exc:
            raise InvalidProviderResponseError from exc

        try:
            return response_model.model_validate(structured_payload)
        except ValidationError as exc:
            raise StructuredOutputValidationError from exc

    def _generate_response(
        self,
        request: GenerationRequest,
        *,
        response_format: dict[str, Any] | None = None,
        think: bool | None = None,
    ) -> GenerationResponse:
        payload = self._build_request_payload(request)
        if response_format is not None:
            payload["format"] = response_format
        if think is None:
            think = request.thinking
        if think is not None:
            payload["think"] = think

        try:
            request_timeout = _bounded_request_timeout(
                request.timeout_seconds,
                self._settings.llm_timeout_seconds,
            )
            if request_timeout is None:
                response = self._client.post(self._chat_url, json=payload)
            else:
                response = self._client.post(
                    self._chat_url,
                    json=payload,
                    timeout=request_timeout,
                )
        except httpx.TimeoutException as exc:
            raise ProviderTimeoutError from exc
        except httpx.ConnectError as exc:
            raise ProviderUnavailableError from exc
        except httpx.RequestError as exc:
            raise ProviderExecutionError from exc
        except httpx.HTTPError as exc:
            raise ProviderExecutionError from exc

        try:
            response.raise_for_status()
        except httpx.HTTPStatusError as exc:
            raise ProviderExecutionError from exc

        try:
            response_payload = response.json()
        except ValueError as exc:
            raise InvalidProviderResponseError from exc

        return self._parse_response(response_payload)

    @property
    def _chat_url(self) -> str:
        return f"{self._settings.llm_base_url.rstrip('/')}/api/chat"

    def _build_request_payload(self, request: GenerationRequest) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self._settings.llm_model,
            "messages": [
                self._message_payload(message) for message in request.messages
            ],
            "stream": False,
        }

        if request.tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.input_schema,
                    },
                }
                for tool in request.tools
            ]

        options: dict[str, Any] = {"num_ctx": self._settings.llm_num_ctx}
        if request.temperature is not None:
            options["temperature"] = request.temperature
        if request.max_tokens is not None:
            options["num_predict"] = request.max_tokens
        payload["options"] = options

        return payload

    @staticmethod
    def _message_payload(message: LLMMessage) -> dict[str, Any]:
        if message.role is MessageRole.TOOL and message.tool_name is None:
            raise InvalidProviderResponseError

        payload: dict[str, Any] = {
            "role": message.role.value,
            "content": message.content or "",
        }

        if message.tool_calls:
            payload["tool_calls"] = [
                {
                    "function": {
                        "name": tool_call.name,
                        "arguments": tool_call.arguments,
                    }
                }
                for tool_call in message.tool_calls
            ]

        if message.role is MessageRole.TOOL:
            payload["tool_name"] = message.tool_name

        return payload

    @classmethod
    def _parse_response(cls, payload: object) -> GenerationResponse:
        try:
            if not isinstance(payload, dict):
                raise TypeError

            message = payload.get("message")
            if not isinstance(message, dict):
                raise TypeError

            raw_tool_calls = message.get("tool_calls", [])
            if not isinstance(raw_tool_calls, list):
                raise TypeError

            tool_calls = [
                cls._parse_tool_call(raw_tool_call) for raw_tool_call in raw_tool_calls
            ]
            return GenerationResponse(
                content=message.get("content"),
                tool_calls=tool_calls,
                finish_reason=payload.get("done_reason"),
                model=payload.get("model"),
                usage=_parse_usage(payload),
            )
        except (TypeError, ValueError, ValidationError) as exc:
            raise InvalidProviderResponseError from exc

    @staticmethod
    def _parse_tool_call(payload: object) -> ToolCall:
        if not isinstance(payload, dict):
            raise TypeError

        function = payload.get("function")
        if not isinstance(function, dict):
            raise TypeError

        return ToolCall(
            call_id=payload.get("id"),
            name=function.get("name"),
            arguments=function.get("arguments"),
        )


__all__ = ["OllamaProvider"]


def _bounded_request_timeout(
    requested: float | None,
    configured: float,
) -> float | None:
    """Use a per-request deadline only when it is tighter than the client cap."""

    if requested is None or requested >= configured:
        return None
    return requested


_USAGE_FIELDS = {
    "prompt_eval_count": "prompt_tokens",
    "prompt_eval_cached_count": "prompt_cached_tokens",
    "eval_count": "output_tokens",
    "total_duration": "total_duration_ns",
    "load_duration": "load_duration_ns",
    "prompt_eval_duration": "prompt_eval_duration_ns",
    "eval_duration": "eval_duration_ns",
}


def _parse_usage(payload: dict[str, Any]) -> GenerationUsage | None:
    """Parse optional Ollama usage without invalidating valid generation text."""

    if not any(field in payload for field in _USAGE_FIELDS):
        return None

    values: dict[str, Any] = {}
    unavailable: list[str] = []
    invalid: list[str] = []
    for provider_field, contract_field in _USAGE_FIELDS.items():
        if provider_field not in payload:
            unavailable.append(contract_field)
            continue
        value = payload[provider_field]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            unavailable.append(contract_field)
            invalid.append(contract_field)
            continue
        values[contract_field] = value

    return GenerationUsage(
        **values,
        unavailable_fields=unavailable,
        invalid_fields=invalid,
    )
