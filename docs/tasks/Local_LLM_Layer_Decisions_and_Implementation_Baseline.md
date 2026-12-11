# Local LLM Layer — Decisions & Implementation Baseline

**Project:** Local Intelligent Academic Advisor  
**Target Branch:** `integration/backend-planning-rag`  
**Document Purpose:** Single approval baseline before implementing the Local LLM layer  
**Status:** **AWAITING USER APPROVAL**  
**Date:** 2026-09-28

---

# 1. Why This Document Exists

This document records the decisions made so far for the Local LLM layer before implementation begins.

Its purpose is to prevent:

- hidden architectural decisions;
- implementation drift;
- premature choices;
- duplicated Planning/RAG logic;
- provider/runtime lock-in;
- rework caused by decisions being taken without explicit approval.

## Working Rule

> No new architectural or product decision should be silently introduced during implementation.

If a decision is not explicitly locked in this document, it should remain deferred until the relevant phase is reached and reviewed.

---

# 2. Existing Repository State

The current integration branch already contains the main deterministic backend capabilities.

## Existing Backend

The backend already provides:

- Python + FastAPI;
- centralized configuration;
- PostgreSQL;
- pgvector;
- SQLAlchemy;
- Alembic;
- Docker Compose;
- structured error handling;
- logging;
- health/readiness infrastructure.

## Existing Planning Layer

The Planning Engine already exposes typed deterministic capabilities through:

```text
PlanningEngine
    ↓
PlanningService
```

Current application-level Planning capabilities include:

- course eligibility;
- degree audit;
- program progress;
- semester validation;
- candidate generation;
- candidate ranking;
- single-semester planning;
- multi-semester planning;
- what-if analysis;
- UEL progress evaluation.

The Local LLM layer must call these existing capabilities.

It must **not** reimplement their academic logic.

## Existing RAG Layer

The RAG subsystem already exposes retrieval through:

```text
RAG Retriever
    ↓
RAGService
```

RAG returns evidence and citation-ready metadata.

The Local LLM layer must call the existing RAG service.

It must **not** reimplement:

- embeddings;
- vector search;
- chunk filtering;
- academic document retrieval logic.

## Current LLM / Orchestration State

The repository currently contains:

```text
backend/app/llm/
backend/app/orchestration/
```

but these are effectively placeholders compared with the completed Planning and RAG layers.

Therefore the Local LLM layer is the next clean architectural boundary.

---

# 3. Core Product Principle

The architecture continues to follow this rule:

```text
LLM                  → understands and communicates
Planning Engine      → computes academic decisions
Structured Data      → contains computational academic truth
RAG                  → retrieves official textual evidence
Student Context      → personalizes decisions
Orchestrator         → coordinates the components
```

## Locked Rule

> The LLM is not the academic authority.

The LLM must never independently invent:

- prerequisites;
- eligibility;
- credit rules;
- graduation requirements;
- degree progress;
- valid semester plans;
- what-if academic outcomes.

Those belong to the deterministic Planning Engine.

---

# 4. Target Local Model

## Locked Target Model

The current target model is:

```text
Qwen3.5-9B
```

This is the model we intend to test and use first.

## Hardware Target

The model will run on a teammate's laptop with:

```text
GPU: NVIDIA RTX 4060 Laptop GPU
VRAM: 8 GB
```

The backend development machine is a separate machine.

---

# 5. Model Quantization Strategy

The full high-precision model is not expected to fit comfortably inside 8 GB VRAM.

Therefore the working deployment strategy is quantized inference.

## Locked Testing Strategy

Start with:

```text
Q4 quantization
```

Then test:

```text
Q5 quantization
```

if the hardware/runtime behaves well enough.

We will compare the versions using real project tasks.

## Decision Criteria

The final Q4 vs Q5 choice will be based on measured results, especially:

- model load reliability;
- VRAM usage;
- system RAM usage;
- generation speed;
- latency;
- Arabic quality;
- English quality;
- structured JSON reliability;
- tool-call reliability;
- overall answer quality.

## Not Locked Yet

The exact final quantization variant is **not yet locked**.

The project will not choose Q4 vs Q5 only from theory.

It will be tested on the actual RTX 4060 8 GB machine.

---

# 6. Local Runtime

## Locked Runtime

The Local LLM runtime will be:

```text
Ollama
```

We are choosing Ollama because the team already has experience using it and it provides a straightforward local model-server workflow.

## Important Separation

The model and runtime are different concepts:

```text
Qwen3.5-9B = the model
Ollama      = the software that loads and serves the model
```

---

# 7. Physical Deployment

The LLM will **not** run on the main development laptop.

The intended setup is:

```text
Developer Laptop
│
│  FastAPI Backend
│
│  network request
▼
Teammate Laptop
│
│  Ollama
│
▼
Qwen3.5-9B
│
▼
RTX 4060 8GB
```

The teammate's laptop will behave like a private LLM server.

---

# 8. Remote Communication

The two laptops may be located in different homes and on different networks.

Therefore the backend will eventually need to communicate with Ollama remotely.

## Locked Architectural Principle

The backend should call the model through a network boundary instead of importing/loading the model directly inside the backend process.

Conceptually:

```text
Backend
   ↓
LLM Provider
   ↓
HTTP / network
   ↓
Ollama server
   ↓
Qwen3.5-9B
```

## Not Yet Decided

The exact secure network method is deliberately deferred.

Possible approaches may later include:

- private VPN/network overlay;
- secure tunnel;
- another controlled private-network approach.

No networking technology is locked yet.

The networking decision will be made during the runtime/remote-connection phase.

---

# 9. Meaning of an API in This Architecture

Using an API here does **not** mean using a cloud LLM.

There is no requirement to use OpenAI or another cloud provider.

The word API only means:

> a standard way for the backend to send a request to the model server and receive a response.

Example conceptual flow:

```text
Backend
   ↓
"Explain this request / choose a tool"
   ↓
Ollama server
   ↓
Qwen
   ↓
structured response
```

The project remains local/self-hosted.

---

# 10. Provider-Neutral Architecture

Even though Ollama is now the selected runtime, the internal application architecture should remain provider-neutral.

Target boundary:

```text
caller
   ↓
LLMService
   ↓
LLMProvider
   ↓
OllamaProvider          ← added in the next runtime phase
   ↓
Ollama
   ↓
Qwen3.5-9B
```

## Why

This lets us replace or upgrade the runtime later without changing:

- Planning;
- RAG;
- tools;
- orchestration;
- application logic.

Ollama-specific code must stay behind the provider interface.

---

# 11. Phase 1 Goal

Phase 1 builds the internal LLM foundation only.

It does **not** yet connect to the real Qwen model.

## Target

Create a stable provider-neutral interface that later supports:

- Ollama;
- normal text generation;
- Arabic and English;
- structured JSON;
- structured tool calling.

Phase 1 should be testable without:

- GPU;
- Qwen;
- Ollama server;
- internet;
- teammate laptop.

---

# 12. Phase 1 Public Architecture

Approved application flow:

```text
caller
   ↓
app.services.llm_service.LLMService
   ↓
app.llm.interface.LLMProvider
```

## LLMService Responsibilities

`LLMService` should:

- provide the application-level LLM boundary;
- delegate to the configured provider;
- preserve/map safe LLM errors.

It must not contain:

- Planning logic;
- RAG logic;
- student-profile logic;
- conversation memory;
- orchestration loops;
- API route logic;
- persistence.

---

# 13. Phase 1 Contracts

The Phase 1 design will introduce provider-neutral contracts.

Expected location:

```text
backend/app/llm/contracts.py
```

## MessageRole

Supported roles:

```text
system
user
assistant
tool
```

## LLMMessage

Represents one provider-neutral LLM message.

Role-specific semantics should remain explicit:

- assistant messages may contain tool calls;
- tool messages may reference the corresponding tool-call ID;
- tool-only fields should not be treated as generic fields for every role.

## ToolDefinition

Contains:

```text
name
description
input_schema
```

`input_schema` must be JSON-Schema-compatible.

It must not expose an Ollama/OpenAI-specific schema format inside the application domain.

## ToolCall

Contains conceptually:

```text
call_id
tool_name
arguments
```

Arguments must be structured data.

The application must not depend on parsing a natural-language sentence such as:

```text
"I think we should call eligibility..."
```

## ToolError

Safe structured tool error:

```text
code
message
details
```

## ToolResult

Conceptually:

```text
call_id
tool_name
success
payload
error
```

Required invariant:

```text
success = true
→ error must be absent

success = false
→ structured error must exist
```

## GenerationRequest

Contains:

- non-empty messages;
- optional tool definitions;
- minimal common generation controls.

Current minimal controls:

```text
temperature
max_tokens
```

Do not add unnecessary model-specific controls during Phase 1.

## GenerationResponse

Contains:

- assistant content;
- and/or tool calls;
- optional finish reason;
- optional returned model identifier.

Required invariant:

```text
GenerationResponse
must contain:
content
OR tool_calls
OR both
```

An entirely empty model response is invalid.

---

# 14. Provider Interface

Expected location:

```text
backend/app/llm/interface.py
```

Provider contract:

```python
generate(request: GenerationRequest) -> GenerationResponse
```

and conceptually:

```python
generate_structured(
    request,
    response_model: type[T]
) -> T
```

No Ollama-specific types should cross this interface.

---

# 15. Structured JSON Output

The Local LLM layer must support validated structured output.

Conceptually:

```text
LLM output
   ↓
JSON parsing
   ↓
Pydantic validation
   ↓
typed application object
```

## Phase 1 Default Behavior

The provider-neutral fallback may:

1. call normal generation;
2. obtain assistant content;
3. parse JSON;
4. validate it against a supplied Pydantic model.

## Future Ollama Provider

The Ollama provider may later use runtime-native structured-output features when useful.

That optimization must not change the application-facing interface.

---

# 16. Structured Output Error Classes

The design distinguishes:

## InvalidProviderResponseError

Used when the model/provider returns output that is malformed or cannot be interpreted as the required JSON structure.

## StructuredOutputValidationError

Used when the output is valid JSON but fails the requested Pydantic schema.

## Provider Errors

Separate errors will cover:

- provider unavailable;
- timeout;
- provider execution failure.

Raw prompts, student data, secrets, or generated sensitive payloads should not be exposed unnecessarily through errors.

---

# 17. Tool Calling

The model layer must support structured tool calling.

Conceptually the model should produce:

```json
{
  "name": "check_course_eligibility",
  "arguments": {
    "...": "..."
  }
}
```

instead of embedding the tool decision inside prose.

## Important

Phase 1 defines generic tool contracts only.

It does **not** implement actual academic tools yet.

---

# 18. Planned Academic Tool Wrappers

After the Phase 1 contracts are stable, thin tool wrappers will be built over the existing services.

Candidate tools include:

```text
check_course_eligibility
degree_audit
validate_semester
plan_semester
plan_multi_semester
what_if_analysis
search_official_documents
```

Possible later tools include:

```text
program_progress
uel_progress
```

The exact first tool set will be confirmed when the Tools phase starts.

---

# 19. Tool Wrapper Rule

A tool wrapper is only an adapter.

Example:

```text
Tool Input
   ↓
validate
   ↓
convert to existing Planning/RAG request
   ↓
existing service call
   ↓
serialize existing structured result
```

## Forbidden

A tool wrapper must never implement logic such as:

```python
if prerequisite not in completed_courses:
    eligible = False
```

That belongs to the Planning Engine.

Similarly, a RAG tool must not perform embeddings or vector search itself.

---

# 20. Planning Tools Must Delegate

Example:

```text
check_course_eligibility
   ↓
PlanningService.check_eligibility(...)
```

Other tools should call the corresponding existing PlanningService methods.

---

# 21. RAG Tool Must Delegate

Conceptually:

```text
search_official_documents
   ↓
RAGService.search(...)
```

The wrapper should return the existing citation-ready RAG evidence structure in a tool-safe representation.

---

# 22. Full Conversation Orchestration Is NOT Part of This Task

This Local LLM task stops before full conversational orchestration.

It does **not** yet implement:

```text
User
 ↓
LLM
 ↓
tool call
 ↓
tool result
 ↓
LLM
 ↓
another tool
 ↓
final answer
```

That belongs to the next stage.

---

# 23. Future Orchestration Stage

The next major task after the LLM layer is stable will connect:

```text
User message
      +
Conversation history
      +
Student context
      ↓
LLM
      ↓
Tool selection
      ↓
Planning / RAG
      ↓
Structured tool result
      ↓
LLM explanation
      ↓
Student
```

That future stage will address:

- multi-turn conversation;
- student context;
- missing-information questions;
- tool execution loops;
- final explanation;
- conversation persistence if required;
- chat/session behavior.

---

# 24. Development Phases

The current working implementation sequence is:

## Phase 1 — LLM Foundation & Contracts

Build:

- provider-neutral contracts;
- LLMProvider interface;
- LLMService;
- structured-output foundation;
- generic tool-call contracts;
- errors;
- unit tests.

No real model runtime yet.

---

## Phase 2 — Ollama Provider + Remote Runtime

Implement:

```text
LLMProvider
    ↓
OllamaProvider
    ↓
remote/local Ollama HTTP interface
```

Then connect to:

```text
Qwen3.5-9B
```

This phase will also decide the actual remote networking method.

---

## Phase 3 — Model Capability Validation

Validate the actual model/runtime on the target hardware.

Tests include:

- English;
- Arabic;
- mixed Arabic/English;
- academic terminology;
- normal generation;
- structured JSON;
- latency;
- reliability;
- Q4 performance;
- Q5 performance if feasible.

---

## Phase 4 — Structured Tool Calling

Validate that the model can reliably:

- receive tool definitions;
- select the correct tool;
- return valid structured arguments;
- handle tool-related errors.

This phase is model/runtime-facing.

---

## Phase 5 — Academic Tool Wrappers

Implement thin wrappers over:

- PlanningService;
- RAGService.

No duplicated academic or retrieval logic.

---

## Phase 6 — Hardening & Tests

Complete:

- unit tests;
- mocked provider tests;
- real Ollama/Qwen smoke tests;
- failure handling;
- timeout handling;
- malformed JSON handling;
- invalid tool-call handling;
- unknown-tool handling;
- Arabic/English regression checks.

---

# 25. Testing Strategy

The standard backend test suite must not depend on the teammate's laptop.

## Local / CI Tests

Must work with:

- fake LLM provider;
- no GPU;
- no Ollama;
- no network;
- no real model.

## Live LLM Tests

Separate explicit tests may require:

- teammate laptop online;
- Ollama running;
- Qwen loaded.

These should not make the normal backend test suite fail when the external laptop is offline.

---

# 26. Parallel Development Strategy

The tools work may be delegated to another developer.

However, delegation should happen only after the Phase 1 contracts are implemented and passing tests.

Reason:

> the second developer needs a stable ToolDefinition / ToolCall / ToolResult and service boundary to build against.

## Parallelization Gate

We will explicitly stop and reassess after:

```text
Phase 1 code complete
        +
Phase 1 tests GREEN
```

At that point the user decides between:

### Option A

One developer continues everything sequentially.

### Option B

Split into parallel tasks:

```text
Main LLM Task
│
├── Ollama provider
├── Qwen connection
├── remote networking
├── structured generation
└── live model tests

Parallel Tools Task
│
├── tool registry if approved
├── eligibility tool
├── audit tool
├── semester-planning tool
├── what-if tool
├── RAG search tool
└── isolated tests
```

No parallel task should be issued before the user approves the split.

---

# 27. Decisions Explicitly Deferred

The following decisions are intentionally **not made yet**.

They will be discussed when their phase begins.

## Runtime/Deployment Details

Although Ollama is locked, the following remain open:

- exact Ollama model package/tag;
- exact Q4 variant;
- exact Q5 variant;
- GPU/CPU offload behavior if relevant;
- context-window setting;
- model memory tuning;
- server startup strategy.

## Networking

Not yet decided:

- exact secure remote connection method;
- private VPN/tunnel choice;
- authentication strategy for the model endpoint;
- network exposure rules.

## Generation Settings

Not yet locked:

- production temperature;
- maximum generation tokens;
- default context length;
- timeout values;
- retries.

## Tool Layer

Not yet locked:

- exact initial tool list;
- tool naming;
- whether a generic ToolRegistry is required;
- exact input schemas for every academic tool;
- tool result normalization strategy.

## Orchestration

Not yet decided:

- conversation-state model;
- chat persistence;
- number of tool-call rounds;
- missing-information policy;
- student-context injection format;
- orchestration state machine;
- advisor escalation integration.

These decisions must not be invented during earlier phases.

---

# 28. Explicit Non-Goals of Phase 1

Do not implement during Phase 1:

- Ollama client;
- Ollama SDK;
- HTTP calls to Ollama;
- Qwen downloads;
- GPU loading;
- quantization setup;
- remote networking;
- student profile;
- conversation memory;
- orchestration loops;
- LLM FastAPI route;
- real Planning tools;
- real RAG tools;
- frontend;
- advisor workflow.

---

# 29. Phase 1 Approved Design

The currently reviewed Phase 1 design proposes:

```text
backend/app/llm/contracts.py
backend/app/llm/interface.py
backend/app/llm/errors.py
backend/app/services/llm_service.py
```

plus focused tests.

## contracts.py

Expected public contracts:

```text
MessageRole
LLMMessage
ToolDefinition
ToolCall
ToolError
ToolResult
GenerationRequest
GenerationResponse
```

## interface.py

Expected:

```text
LLMProvider
```

with:

```text
generate(...)
generate_structured(...)
```

## errors.py

Expected errors for:

```text
provider unavailable
provider timeout
provider execution failure
invalid provider response
structured-output validation failure
invalid/unknown tool call
```

## llm_service.py

Thin application adapter:

```text
caller
   ↓
LLMService
   ↓
LLMProvider
```

No domain logic.

---

# 30. Phase 1 Required Tests

Tests should cover:

- provider replacement;
- dependency isolation;
- normal service delegation;
- structured generation delegation;
- message validation;
- generation-request validation;
- tool-definition validation;
- tool-call validation;
- tool-result invariants;
- malformed JSON classification;
- schema-validation failure;
- provider unavailable behavior;
- timeout behavior;
- provider failure behavior;
- invalid response behavior.

Tests must not require the real model.

---

# 31. Implementation Discipline

During implementation:

1. Inspect existing code before editing.
2. Follow current project conventions.
3. Do not redesign unrelated modules.
4. Keep Planning and RAG behavior unchanged.
5. Do not introduce cloud LLM APIs.
6. Do not commit secrets.
7. Do not add unnecessary dependencies.
8. Do not take deferred decisions early.
9. Surface architectural conflicts instead of silently resolving them.
10. Preserve currently passing tests.

---

# 32. Existing Architectural Source Alignment

This LLM plan remains aligned with the project's existing principles:

- LLM handles communication, intent, tool selection, and explanation.
- Planning is deterministic academic computation.
- RAG is official textual evidence retrieval.
- academic uncertainty must not be guessed.
- Regulation 18 and Regulation 23 remain separated.
- tool wrappers must sit above existing services rather than reproduce them.
- full orchestration is a separate later stage.

---

# 33. Approval Checkpoint

Before implementation begins, confirm the following.

## Model / Runtime

- [ ] Qwen3.5-9B is the target model.
- [ ] Ollama is the runtime.
- [ ] RTX 4060 8GB teammate laptop is the target model host.
- [ ] Q4 is tested first.
- [ ] Q5 is tested afterward if practical.
- [ ] Final quantization is selected from measured results.

## Architecture

- [ ] LLMService → LLMProvider architecture is approved.
- [ ] Ollama will later be implemented behind LLMProvider.
- [ ] Phase 1 remains provider-neutral.
- [ ] Planning and RAG remain unchanged.
- [ ] LLM is not academic authority.

## Phase 1

- [ ] Provider-neutral message contracts approved.
- [ ] Structured-output contract approved.
- [ ] ToolDefinition / ToolCall / ToolResult foundation approved.
- [ ] Error model approved.
- [ ] No runtime integration in Phase 1.
- [ ] No orchestration in Phase 1.
- [ ] No real academic tool wrappers in Phase 1.

## Future Work

- [ ] Remote networking method will be decided in Phase 2.
- [ ] Exact Ollama model/quantization settings will be tested in Phase 2/3.
- [ ] Tool wrappers may become a parallel task after Phase 1 passes.
- [ ] User must approve the parallel-task split before assigning it.
- [ ] Conversation orchestration remains a separate next-stage task.

---

# 34. Final Baseline

If this document is approved, implementation begins from the following baseline:

```text
Target Model
    Qwen3.5-9B

Target Runtime
    Ollama

Hardware
    RTX 4060 8GB on teammate laptop

Deployment
    Remote self-hosted LLM server

Quantization Plan
    Q4 first
    Q5 second if feasible
    choose from measured performance/quality

Internal Architecture
    LLMService
        ↓
    LLMProvider
        ↓
    OllamaProvider (Phase 2)

Academic Tools
    thin wrappers only
        ↓
    existing PlanningService / RAGService

Phase 1
    contracts + provider abstraction + service + errors + tests

After Phase 1
    explicit decision whether to split Tool Wrappers into a parallel task

Not Included Yet
    full conversation orchestration
```

---

# 35. Approval Rule

Approval of this document means:

> Implementation may proceed with Phase 1 only, using the decisions above.

Approval does **not** automatically approve future deferred decisions.

At the start of each later phase, unresolved decisions for that phase must be surfaced and reviewed before implementation continues.
