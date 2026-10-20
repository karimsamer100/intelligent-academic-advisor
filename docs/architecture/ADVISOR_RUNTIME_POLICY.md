# Advisor Runtime Policy (B8)

This document describes the opt-in B8 runtime controls for one advisor turn.
It does not select production values. Unset controls preserve the existing
runtime behavior.

## Whole-turn deadline

`AdvisorOrchestrator` accepts an optional monotonic-clock deadline through
`AdvisorOrchestrationLimits.turn_timeout_seconds`. The clock is sampled before
each provider generation and before each tool execution. A generation request
also carries the remaining seconds as `GenerationRequest.timeout_seconds`.

The Ollama adapter uses that value only when it is tighter than the existing
`LLM_TIMEOUT_SECONDS` client timeout. This keeps the established per-request
provider cap authoritative while allowing an enabled whole-turn policy to
shorten a call. No background task or asynchronous cancellation was added.

The deadline is therefore a cooperative/soft boundary:

- no new generation starts after the deadline;
- no new tool execution starts after the deadline;
- a synchronous provider or tool call already blocking inside its client cannot
  be forcibly interrupted by the orchestrator;
- if a final generation returns after the deadline, its free-form content is
  not used as an academic answer and a deterministic localized fallback is
  rendered;
- validated Planning results obtained before expiry remain in the response,
  including their citations, approval state, authority, uncertainty, and
  human-review metadata.

The existing three tool-round and five tool-execution limits remain unchanged.
B6's one targeted repair generation is not retried after deadline expiry.

## Phase output budgets

The following optional settings map to `GenerationRequest.max_tokens`, which
the Ollama adapter sends as `options.num_predict`:

| Setting | Phase |
| --- | --- |
| `ADVISOR_TOOL_SELECTION_MAX_TOKENS` | provider requests with tools enabled |
| `ADVISOR_REPAIR_MAX_TOKENS` | the single B6 repair generation |
| `ADVISOR_FINAL_MAX_TOKENS` | final requests after tool use is disabled by the existing budget |

`None` means that no application cap is added. This is intentional: no numeric
default was introduced in B8. Tool results are validated and stored separately
from model output, so a generation cap cannot truncate a Planning verdict or
its metadata. A provider response with a length/incomplete completion reason
falls back to deterministic rendering.

The normal final response may still be requested with tools available when
the model is allowed another bounded tool round. Such a request uses the tool
selection budget because it must retain enough capacity for a valid structured
tool call. A future phase distinction for that ambiguous request would be an
architectural decision, not an implicit B8 behavior change.

## Thinking policy

Each phase accepts `model-default`, `enabled`, or `disabled` through:

- `ADVISOR_TOOL_SELECTION_THINKING`
- `ADVISOR_REPAIR_THINKING`
- `ADVISOR_FINAL_THINKING`

The default is `model-default`, represented as `thinking=None`, so normal
Ollama chat requests omit `think` exactly as before. Structured provider calls
continue to force `think=false` as required by the existing structured-output
contract. B8 does not enable `think=false` for tool selection.

The proposed tool-selection optimization remains an owner decision because no
live Qwen latency or tool-quality benchmark is available in this environment.

## Configuration and inspection

The settings are typed in `app.core.config.Settings` and are converted by
`AdvisorOrchestrationLimits.from_settings`. The API dependency passes the
explicit policy to the orchestrator; the live evaluator uses the same mapping.
The effective non-secret values are available from
`AdvisorOrchestrationLimits.metadata()` and are represented in B5 manifests as
configured or unspecified metadata. No passwords, tokens, hostnames, student
identifiers, prompts, or transcripts are included.

## Owner approval still required

Before enabling these controls in `.env`, measure the actual Qwen workload on
the supported hardware. The repository currently records a 60-second Ollama
per-request timeout, three tool rounds, five tool executions, and no observed
application output cap. It does not contain B8 latency or quality measurements.
Candidate values are therefore untested estimates, not defaults or facts:

- a whole-turn value should be chosen from observed p95/p99 multi-generation
  latency and must leave room for Planning/tool execution;
- tool-selection and repair caps should be large enough for valid structured
  calls, while the final cap should cover deterministic-friendly explanations;
- `model-default` should remain the baseline until a live comparison supports
  a phase-specific thinking choice.

## B9 usage metrics and context budgeting

The Ollama `/api/chat` response may provide `prompt_eval_count`,
`prompt_eval_cached_count`, `eval_count`, `total_duration`, `load_duration`,
`prompt_eval_duration`, and `eval_duration`. Token counts are preserved as
provider-reported counts. Ollama documents duration fields in nanoseconds;
evaluation diagnostics may additionally derive milliseconds without replacing
the original values. Missing or invalid fields remain unavailable and do not
become zero.

`GenerationResponse.usage` is internal provider metadata. It is not copied into
student-facing response DTOs. Fake providers may omit it without changing the
existing provider contract behavior.

The optional context estimator accounts for system/user/history messages, tool
definitions, tool-result JSON, structured projections, documentary evidence,
provider framing overhead, and the reserved output budget. It uses a
conservative character heuristic because the exact Qwen/Ollama tokenizer is not
available before generation. Its estimate is never treated as an actual token
count; provider usage is the post-generation source of truth.

`ADVISOR_CONTEXT_BUDGET_MODE` has three values:

- `off` (default): no estimate and no request transformation;
- `diagnostic`: records estimates but sends the original request unchanged;
- `enforce`: requires a context limit and output reserve, compacts only typed
  optional documentary evidence and nonessential assistant history, and falls
  back deterministically if essential system, scope, tool, or Planning context
  cannot fit.

RAG compaction preserves source identifiers, page attribution, and explicit
`truncated`/omission markers. Planning results, approval/review qualifiers,
uncertainty, citations, and prerequisite expression trees are never sliced or
flattened. Full validated tool results remain available to deterministic
rendering even when a compact prompt representation is sent to the model.

Live evaluation reports keep provider usage, estimated context, context-policy
decisions, and independent-oracle results in separate additive fields. Reports
contain numeric diagnostics only; they do not persist raw prompts, retrieved
text, transcripts, or student identifiers.

Context enforcement remains owner-controlled. No B9 context mode or evidence
cap is enabled by default, and no real Qwen context-overflow measurement has
been performed in the current environment.
