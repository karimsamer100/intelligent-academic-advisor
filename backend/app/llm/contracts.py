"""Provider-neutral contracts for the Local LLM boundary."""

from __future__ import annotations

from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class MessageRole(StrEnum):
    """Roles supported by the provider-neutral message contract."""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"


class ThinkingPolicy(StrEnum):
    """Provider-neutral thinking control for an optional generation policy.

    ``MODEL_DEFAULT`` is represented on :class:`GenerationRequest` by
    ``thinking=None``.  It deliberately preserves the runtime's current
    default behavior when no policy is explicitly enabled.
    """

    MODEL_DEFAULT = "model-default"
    ENABLED = "enabled"
    DISABLED = "disabled"


class _LLMModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
    )


class ToolCall(_LLMModel):
    """A structured tool request returned by an LLM provider."""

    call_id: str | None = Field(default=None, min_length=1)
    name: str = Field(min_length=1)
    arguments: dict[str, Any]


class LLMMessage(_LLMModel):
    """A provider-neutral message exchanged with an LLM."""

    role: MessageRole
    content: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    tool_call_id: str | None = Field(default=None, min_length=1)
    tool_name: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _validate_role_semantics(self) -> "LLMMessage":
        has_content = bool(self.content)

        if self.role in {MessageRole.SYSTEM, MessageRole.USER} and not has_content:
            raise ValueError(f"{self.role.value} messages require content")

        if self.role is MessageRole.ASSISTANT:
            if not has_content and not self.tool_calls:
                raise ValueError("assistant messages require content or tool_calls")
        elif self.role is MessageRole.TOOL:
            if not has_content:
                raise ValueError("tool messages require content")
            if self.tool_call_id is None and self.tool_name is None:
                raise ValueError("tool messages require tool_call_id or tool_name")

        if self.role is not MessageRole.ASSISTANT and self.tool_calls:
            raise ValueError("only assistant messages may contain tool_calls")

        if self.role is not MessageRole.TOOL and self.tool_call_id is not None:
            raise ValueError("only tool messages may contain tool_call_id")

        if self.role is not MessageRole.TOOL and self.tool_name is not None:
            raise ValueError("only tool messages may contain tool_name")

        return self


class ToolDefinition(_LLMModel):
    """A provider-neutral description of a callable tool."""

    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    input_schema: dict[str, Any]


class GenerationRequest(_LLMModel):
    """Input supplied to an LLM provider for one generation request."""

    messages: list[LLMMessage] = Field(min_length=1)
    tools: list[ToolDefinition] = Field(default_factory=list)
    temperature: float | None = Field(default=None, ge=0)
    max_tokens: int | None = Field(default=None, gt=0)
    timeout_seconds: float | None = Field(default=None, gt=0)
    thinking: bool | None = None

    @model_validator(mode="after")
    def _reject_duplicate_tool_names(self) -> "GenerationRequest":
        names = [tool.name for tool in self.tools]
        if len(names) != len(set(names)):
            raise ValueError("tools must not contain duplicate names")
        return self


class GenerationUsage(_LLMModel):
    """Provider-reported usage and timing metadata for one generation.

    Ollama reports token counts and durations on the final non-streaming
    response.  The counts below are actual provider observations; they are
    intentionally separate from the tokenizer-free context estimates used by
    the optional B9 budgeting layer.  Durations retain Ollama's documented
    nanosecond unit so conversion cannot silently lose precision.
    """

    source: Literal["provider"] = "provider"
    duration_unit: Literal["nanoseconds"] = "nanoseconds"
    prompt_tokens: int | None = Field(default=None, ge=0)
    prompt_cached_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)
    total_duration_ns: int | None = Field(default=None, ge=0)
    load_duration_ns: int | None = Field(default=None, ge=0)
    prompt_eval_duration_ns: int | None = Field(default=None, ge=0)
    eval_duration_ns: int | None = Field(default=None, ge=0)
    unavailable_fields: list[str] = Field(default_factory=list)
    invalid_fields: list[str] = Field(default_factory=list)


class GenerationResponse(_LLMModel):
    """Provider output containing assistant text, tool calls, or both."""

    content: str | None = None
    tool_calls: list[ToolCall] = Field(default_factory=list)
    finish_reason: str | None = Field(default=None, min_length=1)
    model: str | None = Field(default=None, min_length=1)
    usage: GenerationUsage | None = None

    @model_validator(mode="after")
    def _require_content_or_tool_calls(self) -> "GenerationResponse":
        if not self.content and not self.tool_calls:
            raise ValueError("generation responses require content or tool_calls")
        return self


__all__ = [
    "GenerationRequest",
    "GenerationResponse",
    "GenerationUsage",
    "LLMMessage",
    "MessageRole",
    "ThinkingPolicy",
    "ToolCall",
    "ToolDefinition",
]
