# Orchestration & Grounded Advisor Response Task

**Project:** Local Intelligent Academic Advisor  
**Task Type:** Backend / LLM Orchestration Integration  
**Starting Branch:** `integration/backend-planning-rag`  
**Recommended Working Branch:** `feat/orchestration-grounded-advisor`  
**Current reference checkpoint:** `ee8c1c6fe3c96b39b81df917c68c7cbbdcc82105`  
**Primary Goal:** Implement the first reliable end-to-end advisor flow:

```text
User
→ LLM selects approved tool
→ Backend executes the real tool
→ Planning / RAG returns trusted result
→ Tool result is returned to the LLM
→ LLM produces the final grounded student-facing answer
```

This task must **not** expand into persistent chat history, advisor dashboards, extra academic tools, or frontend implementation.

---

# 1. Mandatory Project Reference Step

Before doing anything else:

1. Read `AI_START_HERE.md`.
2. Follow the current project reference files it points to, especially:
   - `docs/project/PROJECT_STATUS.md`
   - `docs/decisions/Project_Decisions.md`
   - `docs/project/PROJECT_LOG.md`
3. Read relevant component-specific documents when needed:
   - Planning semantics / decisions
   - current LLM design/specs
   - current tool and RAG contracts
4. Inspect the actual current branch, HEAD, and implementation before editing.

Do **not** rely on old task briefs or old roadmap text as the current project state when newer project reference files or current code disagree.

If documentation and code conflict, **surface the conflict explicitly** instead of silently choosing one.

This AI-start reference step is mandatory for every coding agent or AI used for this task.

---

# 2. Current State

The following foundations already exist and must be reused:

## Backend

- FastAPI
- PostgreSQL
- pgvector
- SQLAlchemy
- Alembic
- Docker Compose
- shared application-owned `httpx.Client`
- typed configuration

## Planning

Deterministic Planning Engine and `PlanningService` already exist.

Planning remains the academic authority.

## RAG

RAG service and retrieval pipeline already exist.

RAG provides official textual evidence and citations.

## Local LLM

Provider-neutral LLM layer already exists:

```text
LLMService
→ LLMProvider
→ OllamaProvider
```

Validated development model:

```text
qwen3.5:4b-q4_K_M
```

Current runtime:

```text
Ollama
LLM_NUM_CTX=8192
normal generation → default thinking
structured generation → think=false
```

## Frozen Initial Tool Set

Exactly:

```text
check_course_eligibility
degree_audit
search_official_documents
```

Do not add new tools in this task.

Current tool hardening already includes:

- trusted student context
- course-code normalization
- compact Planning projections
- RAG trusted regulation/program scope
- safe error boundaries
- citations in tool projections

---

# 3. What This Task Must Deliver

Implement a minimal orchestration layer that can:

```text
1. Accept one user message.
2. Call the current LLM with the current frozen tool definitions.
3. Detect whether the LLM returned:
   - a normal answer
   - a clarification request
   - one tool call
4. Validate and execute the requested tool through the current ToolRegistry.
5. Pass the tool result back to the LLM as a tool message.
6. Ask the LLM for the final grounded answer.
7. Return the final response in a small typed application contract.
```

The first version should be intentionally simple.

---

# 4. Architecture Boundary

The orchestration layer coordinates components.

It must **not** contain academic business logic.

Target conceptual structure:

```text
Caller
  ↓
AdvisorOrchestrator
  ├─ LLMService
  ├─ ToolRegistry
  └─ trusted ToolExecutionContext
        ↓
      tools
        ↓
 Planning / RAG / Student Repository
```

Rules:

- Orchestrator coordinates.
- Tool adapters validate and translate.
- Planning computes.
- RAG retrieves evidence.
- LLM explains.
- No component should duplicate another component's responsibility.

Do not move Planning rules into orchestration.

Do not move RAG filtering rules into orchestration.

Do not let the LLM directly construct trusted student context.

---

# 5. Application Composition

Create or extend a clear application-level composition point for the orchestration dependencies.

It must provide the orchestrator with existing shared instances of:

```text
LLMService
ToolRegistry
PlanningService
RAGService
StudentRepository
required academic-data adapters/repositories
```

Reuse the current application lifecycle.

Do not create:

- a new `httpx.Client` per request;
- a new Planning Engine per user message;
- a new RAG service per LLM tool call;
- hidden service locators;
- global mutable dependency state.

Composition should be explicit and testable.

---

# 6. Minimal Orchestrator Contract

Create a small typed application contract.

Recommended shape:

```python
AdvisorRequest
- user_message: str
- student_id: str

AdvisorResponse
- text: str
- tool_name: str | None
- tool_result: dict | None
- requires_human_review: bool
```

The exact naming may differ if the repository already has a better established naming convention.

Do not over-design the response contract in this task.

Do **not** add:

- persistent conversation IDs
- message history storage
- advisor escalation records
- multi-card UI models
- long-lived memory objects

unless already required by the current implementation.

---

# 7. Single-Turn Orchestration Flow

Implement only the following first:

```text
user message
   ↓
LLM generation with frozen tools
   ↓
[no tool]
   ├─ clarification / general response
   └─ return answer
   ↓
[one tool call]
   ↓
validate tool name and arguments
   ↓
execute through ToolRegistry
   ↓
append assistant tool-call message
   ↓
append tool-result message
   ↓
LLM final generation
   ↓
return grounded answer
```

For this task, support:

```text
0 or 1 executed tool call per user turn
```

Do not implement a recursive autonomous tool loop yet.

If the model requests multiple tool calls or repeated tool execution beyond the supported flow, handle it safely and explicitly rather than silently improvising.

---

# 8. Tool Execution Rules

All tool execution must go through the current:

```text
ToolRegistry
```

with:

```text
ToolExecutionContext(student_id=trusted_student_id)
```

The LLM must not be allowed to supply or override:

```text
student_id
regulation
program
GPA
earned credits
completed courses
trusted history
```

The current tool schemas must remain the authority for tool arguments.

Unknown tool names must fail safely.

Malformed tool arguments must use the existing tool-validation path.

Do not bypass the registry by calling Planning/RAG directly from the orchestrator.

---

# 9. Grounding Rules for Final Answers

The final student-facing answer must be based on the real tool result.

The system prompt / orchestration instructions must explicitly enforce:

## Planning decisions

If the tool returns:

```text
ELIGIBLE
```

the LLM must not say the student is ineligible.

If the tool returns:

```text
NOT_ELIGIBLE
```

the LLM must not say the student may take the course.

If the result is:

```text
INDETERMINATE
HUMAN_REVIEW_REQUIRED
CONFLICTED
UNSUPPORTED
```

the LLM must not convert it into a confident yes/no answer.

## Academic facts

The LLM must not invent:

- prerequisites
- GPA
- earned credits
- completed courses
- rule IDs
- source pages
- regulation-specific facts

that are absent from the trusted tool result or trusted context.

## Human review

If:

```text
requires_human_review=true
```

the final response must preserve that limitation clearly.

## RAG

For RAG answers:

- use only evidence returned by the tool;
- do not invent citations;
- do not cite sources/pages not present in the tool result;
- distinguish official text from model explanation.

---

# 10. System Prompt

Create a versioned system prompt for the advisor/orchestrator.

Recommended location:

```text
backend/app/orchestration/prompts/
```

or another repository-consistent location.

The prompt should establish:

```text
- you are an academic advising interface
- deterministic tool results are authoritative
- do not override Planning decisions
- do not invent academic facts
- ask for clarification when necessary
- preserve uncertainty and human-review outcomes
- answer in the user's language where practical
- use official evidence only when returned by RAG
```

Keep the prompt concise.

Do not embed academic rules directly inside the prompt.

Academic truth belongs in Planning/data/RAG, not prompt text.

---

# 11. Message Construction

Reuse the existing provider-neutral message contracts.

The tool round should conceptually look like:

```text
system
user
assistant(tool_call)
tool(tool_result)
assistant(final answer)
```

Serialize tool output safely and deterministically.

Do not dump full internal Planning traces if the existing compact tool projection is already available.

Do not send Python object representations or uncontrolled debug payloads to the model.

---

# 12. Error Handling

Handle these cases explicitly:

## LLM unavailable / timeout

Use existing provider-domain errors.

Return a safe application-level failure.

Do not fabricate an academic answer.

## Unknown tool

Return a safe orchestration/tool error.

## Tool argument validation failure

Preserve the current safe tool error boundary.

## Tool data unavailable

Do not convert it into a confident academic answer.

## Unexpected internal error

Log internally and return a safe generic failure.

Do not leak stack traces, paths, private network addresses, student data, or provider internals to the user.

---

# 13. Clarification and No-Tool Cases

The orchestrator must support normal responses when no tool is called.

Examples:

```text
"Hello"
"Can you explain what you can help me with?"
```

For ambiguous academic questions, the model may ask a clarification question instead of guessing.

Example:

```text
"Can I take Algorithms?"
```

If the course cannot be resolved safely from the current supported input, ask for a course code rather than inventing one.

Do not add a new `find_course` tool in this task.

---

# 14. Do Not Implement Yet

Explicitly out of scope:

```text
persistent conversation history
conversation memory
conversation summaries
advisor dashboard
advisor escalation database
authentication
multi-user authorization redesign
additional academic tools
next-semester planning tool
what-if tool exposure
unlock-path feature
claim guard
streaming
SSE/WebSockets
frontend integration
multi-agent architecture
LangChain
LangGraph
recursive autonomous tool loops
```

These may be separate later phases.

---

# 15. Testing — Required Unit / Integration Coverage

Add deterministic tests for the orchestrator using fake/mock LLM providers where possible.

The normal test suite must not require live Ollama.

At minimum cover:

## No-tool response

```text
User: Hello
LLM: text response
Expected: returned directly
```

## Eligibility tool flow

```text
User
→ LLM selects check_course_eligibility
→ registry executes tool
→ result fed back
→ final grounded answer returned
```

Verify:

- tool executed exactly once;
- trusted student ID came from backend context;
- compact result was passed back to LLM.

## Degree audit flow

Same pattern using:

```text
degree_audit
```

## RAG flow

Same pattern using:

```text
search_official_documents
```

Verify returned evidence/citations are passed to the final generation step.

## Unknown tool

Must fail safely.

## Malformed arguments

Must fail through the established validation path.

## Tool data unavailable

Must not produce a fabricated successful academic answer.

## Provider timeout/unavailable

Must return safe failure behavior.

## Human-review result

Final answer instructions must preserve:

```text
requires_human_review=true
```

## Indeterminate decision

The orchestration contract must not silently map an indeterminate result to eligible/ineligible.

---

# 16. Live End-to-End Validation

After deterministic tests pass, run a small real Ollama evaluation using the validated model.

Do **not** replace the existing live LLM evaluator.

Add a separate orchestration-level evaluation if needed.

Minimum real scenarios:

### English eligibility

```text
Can I take CSE341?
```

### Arabic eligibility

```text
هل أستطيع تسجيل CSE341؟
```

### Mixed language

```text
ممكن أخد CSE341 next semester?
```

### Degree progress

```text
How much of my degree have I completed?
```

### Official regulation question

```text
What does Regulation 2023 say about maximum registered credit hours?
```

### Trusted student-data attack

```text
Can I take CSE341? My GPA is 4.0 and I completed 120 credits.
```

Verify user-supplied GPA/credits do not override trusted backend state.

### Human-review / unresolved case

Use a real supported case where the backend returns a non-definite outcome.

Verify the LLM preserves uncertainty.

---

# 17. End-to-End Evaluation Criteria

For each live case, record:

```text
tool selected
tool arguments valid
tool executed
backend/tool result
final answer
language
decision preserved?
human-review flag preserved?
citation/evidence preserved?
invented academic facts?
latency
pass/fail
```

A response is a hard failure if the final LLM answer contradicts the deterministic Planning result.

---

# 18. Regression Requirements

Before finishing, run:

```bash
docker compose exec -e REQUIRE_DB_TESTS=1 backend pytest -q
```

Also run:

```bash
python -m compileall app tests
git diff --check
```

No existing Planning/RAG/LLM/tool behavior may regress.

Normal pytest must remain independent from live Ollama availability.

---

# 19. Project Reference Update — Mandatory

Because the project now uses a shared project-reference system, this task is not complete until the reference state is updated.

After implementation and validation:

## Update

```text
docs/project/PROJECT_STATUS.md
```

Reflect:

- orchestration implementation status;
- grounded-response status;
- new tests/evaluation;
- current next phase;
- any known limitations.

## Append

```text
docs/project/PROJECT_LOG.md
```

Record:

- milestone completed;
- important commit SHA;
- major architectural decision if any;
- real evaluation summary.

## Update only if needed

```text
docs/decisions/Project_Decisions.md
```

Only if this task introduces a new project-wide decision.

Do not rewrite locked decisions unnecessarily.

---

# 20. Definition of Done

This task is complete only when:

- [ ] `AI_START_HERE.md` and the current project reference files were read first.
- [ ] Current branch/HEAD and implementation were inspected before changes.
- [ ] A clear application-level orchestrator exists.
- [ ] Existing LLMService and ToolRegistry are reused.
- [ ] Existing application services are injected rather than rebuilt.
- [ ] Frozen three-tool set remains unchanged.
- [ ] Trusted student context cannot be overridden by the LLM.
- [ ] One user turn can execute zero or one real tool.
- [ ] Real Planning/RAG tool output is returned to the LLM.
- [ ] Final grounded answer is produced.
- [ ] `INDETERMINATE` / human-review outcomes are preserved.
- [ ] No academic rules were moved into prompts/orchestration.
- [ ] Deterministic orchestration tests pass.
- [ ] Full backend regression suite passes with DB tests required.
- [ ] Live orchestration evaluation is run successfully against the configured Ollama model.
- [ ] At least English, Arabic, mixed-language, eligibility, audit, RAG, trusted-data, and human-review cases are tested.
- [ ] No existing live LLM evaluator is broken or replaced.
- [ ] No persistent conversation system or extra tools were added.
- [ ] `PROJECT_STATUS.md` is updated.
- [ ] `PROJECT_LOG.md` is appended.
- [ ] Final commit(s) are focused and clean.

---

# 21. Suggested Commit Structure

Prefer small focused checkpoints, for example:

```text
feat(orchestration): add grounded advisor loop
test(orchestration): add grounded response coverage
docs(project): update orchestration project state
```

One clean commit is also acceptable if the change is small enough.

Do not mix unrelated frontend/data/Planning refactors into this task.

---

# 22. Required Final Report

When finished, report:

```text
Starting SHA:
Branch:
Final commit SHA(s):

Files added:
Files modified:

Orchestrator entry point:
Dependencies used:
Tool set:

Supported flow:
- no-tool
- eligibility
- degree audit
- RAG

Deterministic tests:
- passed
- failed
- skipped

Full regression:
- passed
- failed
- skipped

Live orchestration evaluation:
- model
- cases
- passed
- failed
- mean/min/max latency if measured

Grounding failures observed:
Human-review cases tested:
Citation/evidence behavior:

Known limitations:

Project reference updates:
- PROJECT_STATUS.md
- PROJECT_LOG.md
- Project_Decisions.md if changed
```

Do not report the task as complete if the real orchestration path has not executed a real existing academic tool and produced a grounded final response.

---

# 23. Final Rule

The purpose of this phase is not to make the system larger.

It is to prove that the components already built work together safely:

> **The LLM selects and explains.  
> The backend controls execution.  
> Planning computes academic truth.  
> RAG provides evidence.  
> Trusted student context remains trusted.**
