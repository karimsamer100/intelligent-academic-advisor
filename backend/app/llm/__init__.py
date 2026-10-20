"""Provider-neutral contracts for the Local LLM layer."""

from app.llm.contracts import (
    GenerationRequest,
    GenerationResponse,
    GenerationUsage,
    LLMMessage,
    MessageRole,
    ThinkingPolicy,
    ToolCall,
    ToolDefinition,
)
from app.llm.context_budget import (
    ContextBudgetDecision,
    ContextBudgetMode,
    ContextBudgetPolicy,
    ContextBudgetStatus,
    ContextEstimate,
    PreparedGenerationRequest,
    estimate_generation_context,
    prepare_generation_request,
)
from app.llm.errors import (
    InvalidProviderResponseError,
    LLMProviderError,
    ProviderExecutionError,
    ProviderTimeoutError,
    ProviderUnavailableError,
    StructuredOutputValidationError,
)
from app.llm.interface import LLMProvider

__all__ = [
    "GenerationRequest",
    "GenerationResponse",
    "GenerationUsage",
    "ContextBudgetDecision",
    "ContextBudgetMode",
    "ContextBudgetPolicy",
    "ContextBudgetStatus",
    "ContextEstimate",
    "InvalidProviderResponseError",
    "LLMMessage",
    "LLMProvider",
    "LLMProviderError",
    "MessageRole",
    "ThinkingPolicy",
    "ProviderExecutionError",
    "ProviderTimeoutError",
    "ProviderUnavailableError",
    "StructuredOutputValidationError",
    "ToolCall",
    "ToolDefinition",
    "PreparedGenerationRequest",
    "estimate_generation_context",
    "prepare_generation_request",
]
