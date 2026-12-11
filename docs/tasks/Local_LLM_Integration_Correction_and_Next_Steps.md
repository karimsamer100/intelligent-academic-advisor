# Local LLM Integration — Correction & Next-Step Execution Prompt

You are continuing work on the **Local Intelligent Academic Advisor** repository:

`https://github.com/karimsamer100/intelligent-academic-advisor`

Work from the latest:

`integration/backend-planning-rag`

The current branch already includes:

- Backend foundation
- PostgreSQL + pgvector
- Planning Engine integration
- RAG integration
- Provider-neutral LLM contracts
- `LLMProvider`
- `LLMService`
- `OllamaProvider`
- structured JSON generation support
- initial academic tools:
  - `check_course_eligibility`
  - `degree_audit`
  - `search_official_documents`
- a `ToolRegistry`
- temporary JSON-backed student state for development

**Important:** do not restart the architecture from scratch. The current LLM foundation is mostly valid. We want to simplify, correct a few architectural issues, and then focus on the real model/runtime validation.

---

## Core architecture that must remain

```text
LLM
→ understands user intent
→ selects tools
→ explains results

Planning Engine
→ computes academic decisions

RAG
→ retrieves official textual evidence

Student Context
→ provides trusted student state

Orchestration
→ will later coordinate everything
```

The LLM is **never the academic authority**.

Do not duplicate Planning or RAG logic inside the LLM/tool layer.

---

## Keep these existing parts

Keep the following unless a concrete bug is found:

```text
LLMService
LLMProvider
GenerationRequest
GenerationResponse
LLMMessage
ToolDefinition
ToolCall
OllamaProvider
structured-output support
safe provider-domain errors
```

Do not remove the existing Ollama provider just because we want to simplify.

The current provider-neutral architecture is correct:

```text
caller
  ↓
LLMService
  ↓
LLMProvider
  ↓
OllamaProvider
  ↓
Ollama
  ↓
Qwen3.5-9B
```

---

## Current target runtime/model

Target:

```text
Model: Qwen3.5-9B
Runtime: Ollama
Quantization: Q4_K_M first
Hardware: RTX 4060 Laptop GPU 8GB VRAM
```

Q5 may be tested later only if Q4 behaves well enough.

Do not change model/runtime unless testing provides a strong reason.

---

# FIRST: fix the current architectural issues

Before adding any new tools or orchestration, inspect the current implementation and make the following corrections.

## 1. Fix `tools/factory.py`

The current tool factory should **not construct the Planning Engine itself**.

It currently builds things such as:

```text
RuleEvaluator
EligibilityService
DegreeAuditService
PlanningEngine
PlanningService
```

This is the wrong responsibility for the tools layer.

Tools must consume existing application services.

Desired direction:

```text
application composition
    ↓
PlanningService
RAGService
StudentRepository
AcademicData source
    ↓
ToolRegistry
```

The tool layer must not rebuild Planning Engine internals.

Refactor composition so:

- `PlanningService` is injected
- `RAGService` is injected
- `StudentRepository` is injected
- academic data/repository boundary is injected where required

Keep tools thin.

---

## 2. Fix Academic Data path confusion

Do not treat:

```text
data/academic/
```

and:

```text
data/academic_foundation/
```

as the same runtime source.

The structured Planning data and the external RAG/source-document foundation are different concerns.

Prefer dependency injection instead of making tools discover/load academic data themselves.

If configuration paths need to be separated, do that explicitly.

Do not silently reuse `ACADEMIC_DATA_FOUNDATION_PATH` for structured Planning data unless that is actually correct.

---

## 3. Treat `JsonStudentRepository` as temporary development support

Keep it if useful for testing, but do **not** treat it as the final student architecture.

It is only a temporary source:

```text
JSON
→ StudentRepository
→ StudentState
```

Do not keep expanding the student JSON layer right now.

The final student/runtime persistence can later move to PostgreSQL without changing the `StudentRepository` contract.

---

## 4. Do not add more tools yet

Freeze the current tool set:

```text
check_course_eligibility
degree_audit
search_official_documents
```

Do not add:

```text
semester planner
multi-semester planner
what-if
UEL
program progress
advisor tools
```

yet.

First prove the model/runtime works reliably with the existing three tools.

---

## 5. Do not over-engineer `ToolRegistry`

The existing registry can remain if it is small and useful.

Do not add:

```text
plugin discovery
dynamic loading
namespaces
priorities
middleware
hooks
lifecycle framework
complex routing
```

unless a real requirement appears later.

Keep it simple.

---

## 6. Keep trusted student context outside LLM-controlled arguments

This current idea is good and must remain.

The LLM may provide:

```text
course_code
query
document type
language
```

But it must **not** be allowed to invent:

```text
student_id
regulation
program
GPA
academic history
earned credits
current registration
```

These must come from trusted server-side context:

```text
ToolExecutionContext
→ StudentRepository
→ StudentState
```

Preserve this design.

---

## 7. Do not treat raw Planning result serialization as the final LLM-facing contract

Currently some tools return:

```python
result.to_dict()
```

This may be acceptable temporarily.

But do **not** lock it as the final contract.

Planning results may contain:

```text
long decision traces
internal metadata
rule result arrays
detailed requirement evaluations
```

Later we will likely expose a smaller tool-facing projection, for example:

```json
{
  "decision": "ELIGIBLE",
  "authoritative": true,
  "requires_human_review": false,
  "reasons": [],
  "conditions": []
}
```

For now:

- do not redesign all outputs immediately
- but document clearly that raw `.to_dict()` is temporary
- do not build orchestration assumptions around the raw full payload

---

# THEN: focus on the real work

The biggest missing part is **real Qwen/Ollama validation**.

We have enough mocked/unit tests already.

Do not spend the next phase adding dozens of more mocked adapter tests.

---

## Real runtime validation is now Priority #1

Connect the backend/provider to a real Ollama instance running:

```text
qwen3.5:9b-q4_K_M
```

on the RTX 4060 8GB machine.

Validate:

```text
model starts reliably
backend reaches Ollama
simple generation works
Arabic works
English works
mixed Arabic/English works
structured JSON works
tool definitions are accepted
correct tool is selected
tool arguments are valid
model does not invent academic facts when tools are required
```

---

## Add a small real-model evaluation set

Create a lightweight evaluation area, for example:

```text
evals/llm/
```

Do not create a giant benchmark system.

Start with around 10–20 high-value cases.

Include cases such as:

```text
1. casual greeting → no academic tool

2. "Can I take CSE341?"
   → check_course_eligibility

3. Arabic equivalent
   → check_course_eligibility

4. "What does regulation 2023 say about maximum credit load?"
   → search_official_documents

5. "How much of my degree have I completed?"
   → degree_audit

6. ambiguous course name/code
   → clarification or safe failure

7. request where academic fact must not be answered from model memory
   → tool required

8. structured JSON output
   → valid schema

9. Arabic + English technical mixed message

10. unsupported/general question
    → normal response or clarification, not random academic tool
```

Capture:

```text
selected tool
arguments
response validity
latency
failures
```

---

## Measure runtime behavior

For Q4, measure:

```text
load success
VRAM usage
RAM usage
time to first token
generation speed
total latency
structured output reliability
tool-call reliability
Arabic quality
English quality
```

Do not optimize prematurely.

Record actual numbers.

---

## Context window

Do not use extremely large context just because the model supports it.

Start with a practical context size such as:

```text
8K
```

or:

```text
16K
```

Test actual memory/latency.

Do not assume 32K/128K/256K is useful on 8GB VRAM.

---

## Thinking mode

Qwen/Ollama may support thinking/reasoning behavior.

Do not permanently lock:

```text
thinking on
```

or:

```text
thinking off
```

without testing.

Compare both for:

```text
tool selection accuracy
response quality
latency
reliability
```

Then choose based on results.

---

# Backend application wiring

After the real provider is proven, wire it properly into the backend application.

The current repository has:

```text
OllamaProvider
LLMService
```

but they are not yet part of application dependency composition.

Add a clean application dependency boundary such as:

```text
get_llm_provider()
get_llm_service()
```

or an equivalent project-consistent composition.

Do **not** build the final chat API yet.

This step is only to make the LLM service a proper backend dependency.

---

## HTTP client lifecycle

The current Ollama provider creates an `httpx.Client`.

Ensure the client has a clean lifecycle.

Avoid:

```text
creating a new unmanaged HTTP client for every request
```

Prefer:

```text
application-scoped or appropriately managed client
```

and close it during application shutdown.

Do not build an elaborate client manager.

Keep it simple and correct.

---

# Tool descriptions

Do not spend a lot of time hand-tuning descriptions before real testing.

But the current descriptions may be too generic.

Improve them only based on actual tool-selection failures.

Example direction:

```text
check_course_eligibility:
Use when the student asks whether they can register for a specific course
based on prerequisites, corequisites, academic status, and trusted student data.
Do not use for general regulation questions.
```

Use evaluation results to tune descriptions.

---

# Tool correlation / call IDs

Do not expand provider-neutral call-id abstraction further unless needed.

Keep current support if stable.

Do not build additional correlation infrastructure prematurely.

---

# Testing strategy

Keep the existing unit tests.

Do not rewrite them unnecessarily.

Separate:

```text
unit tests
mocked provider tests
live Ollama smoke/evaluation tests
```

Normal CI must not require the remote GPU laptop.

Live model tests should run explicitly when the model host is available.

---

# Do NOT implement yet

Do not implement:

```text
full conversation orchestration
persistent chat history
final chat API
conversation summarization
long-term memory
authentication
advisor workflow
admin workflow
additional academic tools
full student PostgreSQL persistence
Prometheus/Grafana
load testing infrastructure
distributed queues
agent framework
LangChain/LangGraph unless a real need appears
```

These are later stages.

---

# Desired immediate sequence

Follow this order:

```text
1. Inspect current LLM/tool implementation

2. Fix tool composition:
   - no PlanningEngine construction inside tools
   - inject existing services

3. Clarify/separate structured Academic Data dependencies

4. Freeze tool set at 3 tools

5. Connect to real Ollama/Qwen3.5-9B Q4

6. Run real generation tests

7. Run Arabic/English/mixed-language tests

8. Run structured JSON tests

9. Run real tool-selection tests

10. Measure latency/VRAM/runtime behavior

11. Test practical context length

12. Test thinking mode if relevant

13. Add clean LLMService application dependency wiring

14. Fix HTTP client lifecycle

15. Run full backend + Planning + RAG regression

16. Stop and report results
```

Do not proceed into orchestration automatically.

---

# Required checkpoint before next stage

Stop and report:

```text
exact commit SHA

files changed

architectural fixes made

Qwen model/tag used

hardware used

context size

thinking setting

VRAM usage

latency

Arabic result

English result

structured JSON result

tool-selection results

failed evaluation cases

full pytest result

open issues
```

Then wait for approval before starting orchestration.

---

# Core rule

The priority now is **not more abstractions**.

The priority is:

```text
prove the real model works
prove tool selection works
prove structured output works
measure performance
preserve Planning/RAG boundaries
```

Prefer simple working integration over additional framework code.

If you encounter a decision not covered here, surface it before inventing a new architecture.
