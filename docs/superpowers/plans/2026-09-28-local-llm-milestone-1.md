# Local LLM Milestone 1 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** Add the minimal provider-neutral LLM contracts, provider protocol, safe provider-domain errors, and thin `LLMService` without adding a runtime or structured-output support.

**Architecture:** Pydantic contracts live under `app.llm.contracts`; `app.llm.interface.LLMProvider` is a structural provider seam; and `app.services.llm_service.LLMService` delegates `GenerationRequest` unchanged to the injected provider and returns its `GenerationResponse` unchanged. Provider-specific error translation remains outside the service.

**Tech Stack:** Python 3.12, Pydantic 2, `typing.Protocol`, pytest. No new dependency.

**Spec:** `docs/superpowers/specs/2026-09-28-local-llm-phase1-design.md`

## Global Constraints

- Do not add Ollama, Qwen, networking, SDKs, HTTP calls, model downloads, or runtime behavior.
- Do not add `generate_structured`, `ToolResult`, `ToolError`, tool execution, orchestration, API routes, persistence, or academic/RAG logic.
- `LLMService` must not catch, inspect, translate, or reinterpret raw provider transport/runtime exceptions.
- Existing Planning and RAG behavior and tests must remain unchanged.
- Do not modify unrelated untracked QA/UX notes.
- Do not commit.

## Review Focus

- A system/user/tool message with missing or blank required content must be rejected; cover in `test_message_contracts_reject_missing_role_content`.
- Tool calls must only occur on assistant messages, and tool messages must carry a non-empty call id; cover in `test_message_contracts_enforce_role_semantics`.
- Duplicate tool names must be rejected while different names remain valid; cover in `test_generation_request_rejects_duplicate_tool_names`.
- A generation response with no content and no tool calls must be rejected, while text-only, tool-only, and combined responses pass; cover in the response contract tests.
- A provider-domain exception must propagate with identity intact and without service-side transport mapping; cover in `test_llm_service_propagates_provider_error_unchanged`.

### Task 1: Provider-neutral contracts

**Files:**
- Create: `backend/app/llm/contracts.py`
- Create: `backend/tests/llm/__init__.py`
- Create: `backend/tests/llm/test_contracts.py`

**Interfaces:**
- Produces `MessageRole`, `LLMMessage`, `ToolDefinition`, `ToolCall`, `GenerationRequest`, and `GenerationResponse`.
- `ToolDefinition.input_schema` is `dict[str, Any]` and remains provider-neutral.
- `GenerationRequest.messages` is a non-empty list; `tools` defaults to an empty list; `temperature` is optional `float >= 0`; `max_tokens` is optional positive `int`.
- `GenerationResponse.content` is optional text; `tool_calls` defaults to an empty list; `finish_reason` and `model` are optional non-empty strings; content or at least one tool call is required.

- [ ] **Step 1: Write the failing contract tests**

  Add tests for valid system/user/assistant/tool messages, assistant tool calls, empty-message rejection, role-semantic rejection, required request messages, duplicate tool-name rejection, structured tool arguments, text-only/tool-only/combined responses, and empty-response rejection.

- [ ] **Step 2: Run the contract tests to verify they fail**

  Run: `pytest tests/llm/test_contracts.py -q`

  Expected: collection/import failure because `app.llm.contracts` does not yet exist.

- [ ] **Step 3: Implement the strict Pydantic contracts**

  Use `ConfigDict(extra="forbid", str_strip_whitespace=True)` and model validators only for the stated role, duplicate-name, and non-empty-response invariants. Keep content fields narrow: `LLMMessage` has `role`, optional `content`, `tool_calls`, and optional `tool_call_id`; it has no generic metadata or provider-specific fields.

- [ ] **Step 4: Run the contract tests to verify they pass**

  Run: `pytest tests/llm/test_contracts.py -q`

  Expected: all contract tests pass without external services.

### Task 2: Provider seam and provider-domain errors

**Files:**
- Create: `backend/app/llm/interface.py`
- Create: `backend/app/llm/errors.py`
- Create: `backend/tests/llm/test_interface.py`

**Interfaces:**
- `@runtime_checkable class LLMProvider(Protocol)` exposes only `generate(self, request: GenerationRequest) -> GenerationResponse`.
- `LLMProviderError` is the base exception with safe fixed messages; subclasses are `ProviderUnavailableError`, `ProviderTimeoutError`, `ProviderExecutionError`, and `InvalidProviderResponseError`.

- [ ] **Step 1: Write the failing provider-boundary tests**

  Define a local fake provider implementing `generate`, assert it satisfies the provider protocol, assert the four provider errors inherit from `LLMProviderError`, and assert no structured-generation method is part of the protocol contract.

- [ ] **Step 2: Run the provider-boundary tests to verify they fail**

  Run: `pytest tests/llm/test_interface.py -q`

  Expected: import failure because the interface and errors modules do not yet exist.

- [ ] **Step 3: Implement the provider protocol and safe errors**

  Keep the protocol free of runtime types and keep errors independent of `app.core.exceptions`; future provider adapters will raise these errors using exception chaining without exposing raw transport details in the public message.

- [ ] **Step 4: Run the provider-boundary tests to verify they pass**

  Run: `pytest tests/llm/test_interface.py -q`

  Expected: all provider-boundary tests pass.

### Task 3: Thin LLM service and public package exports

**Files:**
- Create: `backend/app/services/llm_service.py`
- Modify: `backend/app/llm/__init__.py`
- Create: `backend/tests/llm/test_service.py`

**Interfaces:**
- `LLMService.__init__(self, provider: LLMProvider) -> None` stores the injected provider.
- `LLMService.generate(self, request: GenerationRequest) -> GenerationResponse` calls exactly `provider.generate(request)` and returns its exact result.
- `app.llm` exports only the intentional contracts, `LLMProvider`, and provider-domain errors; `LLMService` remains under `app.services`.

- [ ] **Step 1: Write the failing service tests**

  Use a fake provider that records the request and returns a sentinel `GenerationResponse`; assert request identity, response identity, provider replacement with a second fake, and unchanged propagation of a `ProviderExecutionError` instance.

- [ ] **Step 2: Run the service tests to verify they fail**

  Run: `pytest tests/llm/test_service.py -q`

  Expected: import failure because `LLMService` does not yet exist.

- [ ] **Step 3: Implement delegation and exports**

  Do not add runtime validation, logging, retrying, exception mapping, tool execution, or request/response transformation. Re-export only stable public symbols.

- [ ] **Step 4: Run all focused LLM tests**

  Run: `pytest tests/llm -q`

  Expected: all focused tests pass.

### Task 4: Align the design spec and perform repository verification

**Files:**
- Modify: `docs/superpowers/specs/2026-09-28-local-llm-phase1-design.md`

- [ ] **Step 1: Self-check the spec against Milestone 1**

  Confirm it excludes structured JSON, `generate_structured`, `ToolResult`, `ToolError`, tool execution, unknown-tool errors, and service-side transport mapping; state that a future Ollama provider owns runtime error translation and structured JSON begins in Milestone 2.

- [ ] **Step 2: Run the complete backend regression suite**

  Run from `backend/`: `pytest -q`

  Expected: all non-integration tests pass and only environment-dependent integration tests skip when PostgreSQL/pgvector is unavailable.

- [ ] **Step 3: Run compilation and diff checks**

  Run from the repository root:

  ```powershell
  python -m compileall backend/app backend/tests
  git diff --check
  git diff --stat
  ```

  Expected: compileall exits 0, diff check emits no whitespace errors, and the stat lists only Milestone 1/spec files plus the new tests; unrelated untracked notes remain untouched.
