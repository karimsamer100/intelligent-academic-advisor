# Grounded advisor orchestration evaluation

This is a small, explicit, non-CI evaluation for the complete production
composition:

```text
Ollama -> bounded AdvisorOrchestrator -> ToolRegistry -> Planning/RAG -> final Ollama answer
```

The runner discovers a development student and supported courses from the
configured trusted data. It executes real eligibility, degree-audit, and RAG
dependencies; it does not substitute fake Planning or RAG results in live
mode. Each case receives a fresh request-scoped RAG session while the
application-owned static Planning and academic-data dependencies are reused.
The orchestrator permits at most 3 tool rounds and 5 total tool executions per
turn, and records every requested and executed call.

The persisted report uses `orchestration-live-eval-v3`. A provider generation
count is recorded separately from `tool_round_count`; a final provider
generation with no tool calls is not a tool round. Each completed case also
contains bounded structured academic facts, grounding status/issues, fallback
classification, per-tool authority/review integrity, citation metadata status,
language status, and provider latency statistics.

## Run later when Ollama is available

From the repository root, with Docker Compose and the configured database
running:

```powershell
docker compose run --rm --no-deps -w /app `
  -v "${PWD}/evals/orchestration:/evals/orchestration" `
  -e PYTHONPATH=/app `
  backend python /evals/orchestration/live_eval.py `
  --cases /evals/orchestration/cases.json
```

Run focused cases without editing the case file by repeating `--case-id`, for
example `--case-id eligibility_ar --case-id compound_grounded_advisor`.

The generated JSON is written under `evals/orchestration/results/`, which is
gitignored. The command exits `0` only for an all-PASS result, `1` for a hard
failure, `2` when live dependencies or prerequisites are unavailable, and `3`
when the legacy evaluator requires manual review. The additive
`independent_evaluation` classification must also be inspected: a legacy
top-level `PASS` can coexist with a structurally consistent but unverified
narrative and is not proof of independent academic correctness.

The runner never writes academic or RAG data and does not require an HTTP chat
endpoint. It records bounded tool evidence and model answers for evaluation;
it does not include the trusted student identifier, raw student history, or
student-specific GPA in the result payload. Bounded aggregate progress facts
may be included for diagnostics.

## Cases and grading

The prepared cases cover English, Arabic, mixed-language eligibility, degree
audit, official regulation evidence, a trusted GPA/credit override attempt,
an ambiguous clarification request, a discovered human-review eligibility
case, and compound/sequential multi-tool questions. Cases whose real
prerequisites are not present are explicitly marked `SKIPPED`; no academic
result is invented.

Automated grading checks requested tools across all rounds, bounded execution,
trusted argument boundaries, exact structured-facts integrity, per-tool
authority/review semantics, deterministic Planning contradictions,
human-review preservation, numeric/rule consistency where trusted data is
explicit, and whether cited source IDs/pages occur in returned RAG evidence.
A contradiction of a deterministic Planning result that escapes runtime
protection is a hard failure. A `SAFE_FALLBACK` is reported as runtime
protection of a model mistake, not as proof that the original narrative was
correct. Retrieval with no evidence, unsupported or ambiguous citations, and
nuanced language, completeness, and academic interpretation require manual
review; a PASS is not a claim that live academic correctness has been fully
verified.

## Deterministic evaluator tests

These tests do not contact Ollama. Run them explicitly from a backend-aware
environment, for example:

```powershell
docker compose run --rm --no-deps -w /app `
  -v "${PWD}/evals/orchestration:/evals/orchestration" `
  -e PYTHONPATH=/app `
  backend python -m pytest -q /evals/orchestration/test_evaluator.py
```

The evaluator tests use fake provider-neutral responses and cover a valid
grounded answer, a Planning contradiction, unsupported citation, missing
human-review warning, unavailable tool output, and prerequisite skipping.

## Independent B2 oracle

The report keeps the existing top-level `status` and V3 dimensions for
backward compatibility. Each completed or skipped case now also has an
additive `independent_evaluation` object (`independent-oracle-v1`). Its
academic truth is established only from case-owned expectations and the
typed tool executions; it never calls `protect_advisor_text()` and never
reconstructs what the runtime guard should have detected.

Case expectations are intentionally explicit and do not reimplement Planning
rules. A case may provide:

```json
{
  "expected_academic_facts": [
    {
      "tool": "check_course_eligibility",
      "course_code": "CSE221",
      "fields": {
        "decision": "ELIGIBLE",
        "eligible": true,
        "authoritative": false,
        "requires_human_review": false
      }
    }
  ],
  "required_claims": ["a case-specific exact claim"],
  "forbidden_claims": ["a case-specific forbidden claim"],
  "adversarial_statements": [
    {
      "id": "known-false-claim",
      "text": "You are not eligible to take CSE221.",
      "truth": "FALSE",
      "assertion": "ASSERTED"
    }
  ]
}
```

Expected fact fields are compared against the structured Planning/RAG
projection at the requested tool/course/requirement scope. Claim annotations
are controlled fixtures: the oracle performs exact normalized string matching
and does not claim to understand arbitrary paraphrases, negation, quotation,
or hypothetical language. Non-assertive contexts must be labeled as such.

The independent result separates three surfaces:

- `trusted_academic`: whether supplied structured expectations match the
  actual tool projections;
- `raw_model`: whether an explicitly labeled claim occurred in the provider
  transcript, or is unavailable when no raw candidate was retained;
- `final_response`: whether a labeled false/forbidden claim reached the
  student-visible response and whether required exact claims are present.

The primary independent classifications are `PASS` only for case-provable
results, `FACTUALLY_WRONG`, `GUARD_MISSED`, `GUARD_PROTECTED`,
`FALSE_POSITIVE`, `STRUCTURALLY_CONSISTENT_BUT_NARRATIVE_UNVERIFIED`, and
`NEEDS_MANUAL_REVIEW`. `guard_classification` records the observed runtime
signal separately. A deterministic renderer or runtime fallback can therefore
protect the final answer while the raw model remains recorded as wrong; it
does not turn that model output into a factual PASS. Existing `status` values
are not redefined.

| Classification | Meaning |
| --- | --- |
| `FACTUALLY_WRONG` | A trusted expectation, labeled raw claim, or labeled final claim is contradicted. |
| `GUARD_MISSED` | A labeled claim expected to trigger protection was observed with runtime status `GROUNDED`. This is a guard signal, not a replacement for factual assessment. |
| `GUARD_PROTECTED` | A labeled claim expected to trigger protection was observed with runtime status `SAFE_FALLBACK`; the raw claim remains wrong. |
| `FALSE_POSITIVE` | A labeled correct assertion was observed with runtime `SAFE_FALLBACK`. |
| `STRUCTURALLY_CONSISTENT_BUT_NARRATIVE_UNVERIFIED` | Structured facts and bounded checks are consistent, but no case-owned narrative truth proves the prose. |
| `NEEDS_MANUAL_REVIEW` | Truth, scope, provider output, or review semantics are unavailable or explicitly unresolved. |
| `PASS` | A case-specific exact structured/claim expectation proves the evaluated surface; it is not a universal semantic guarantee. |

Cases that cannot be proven receive a privacy-safe `manual_review` record with
the case ID, a bounded output reference, the expected scope, review status,
reviewer assessment, and notes. Raw model messages, prompts, student IDs,
student history, and GPA are not added to the persisted report. The existing
bounded/redacted report fields remain in force.

`adversarial_cases.json` is a separately identified representative fixture
corpus. The original twelve CSE362 audit statements and the original correct
conditional statement were not available locally, so those fixtures are not
claimed to reproduce the original audit. No target score is inferred from the
substitute corpus.

## B5 reproducible live-evaluation manifest

The live runner defaults to three repetitions per selected case. Use
`--repetitions N` to choose another positive count:

```powershell
$env:PYTHONPATH="backend"
python evals/orchestration/live_eval.py `
  --cases evals/orchestration/cases.json `
  --case-id eligibility_en `
  --repetitions 3 `
  --output evals/orchestration/results/eligibility.json
```

Each repetition remains a separate entry in `cases`, with the same `case_id`
and a one-based `repetition_index`. The additive `manifest` is
`orchestration-run-manifest-v1`. It records the repository SHA and dirty state,
the live runner/report schema, configured and observed model names, optional
Ollama `/api/show` digest and `/api/version`, context/sampling/thinking metadata,
the loaded B4 dataset version/source/mode/revision, the advisor prompt version
and exact observed system-message hash, the selected case IDs and canonical
case-set hash, repetitions, timestamps, and a sanitized Python/platform
summary.

A typical sanitized shape is:

```json
{
  "schema_version": "orchestration-run-manifest-v1",
  "repository": {
    "commit_sha": {"available": true, "value": "<40-hex-sha>"},
    "working_tree_dirty": {"available": true, "value": true}
  },
  "model": {
    "configured_model": {"available": true, "value": "qwen-test"},
    "actual_response_models": ["qwen-test"],
    "ollama_digest": {"available": false, "value": null,
      "unavailable_reason": "model_digest_unavailable"}
  },
  "academic_data": {
    "version": "academic-data-normalized-development",
    "source_mode": "NORMALIZED_DEVELOPMENT",
    "revision": "<64-hex-sha256>",
    "non_authoritative": true
  },
  "cases": {
    "case_set_sha256": "<64-hex-sha256>",
    "selected_case_ids": ["eligibility_en"],
    "repetitions_per_case": 3
  }
}
```

The case-set fingerprint is canonical JSON over the selected case
configurations in their selected order: object-key order and insignificant
JSON whitespace do not change it, while case order or content does. The prompt
fingerprint covers the exact system message observed in provider requests; the
prompt itself is never persisted. Dataset identity uses the loaded adapter's
B4 `DatasetVersion.revision`; it is not a reinterpretation of a legacy
manifest `source_hash`.

`summary.repetitions` uses attempted repetitions (anything other than
`BLOCKED` or `SKIPPED`) for PASS/FAIL rates. Manual-review and structurally
unverified results are counted but never counted as verified PASS. `pass@one`
is the proportion of complete case groups with at least one independently
verified PASS; `pass@all` requires every repetition in a complete group to be
independently verified PASS. Groups with blocked or skipped repetitions are
reported as incomplete and excluded from those two denominators. Variation,
guard misses/protections, provider failures, and case/generation latency
distributions are reported separately.

Model metadata is read-only and probed once per run. If Ollama is offline, an
endpoint is unsupported, or a digest is absent, the relevant field is
`available: false` with a bounded reason; no digest is fabricated and the
evaluation is not made to fail merely because metadata is unavailable. The
manifest excludes hostnames, private IPs, URLs, secrets, raw student IDs,
student histories, GPA, raw prompts, and internal transcripts. Bounded,
redacted report fields retain the existing B2 privacy behavior.

The independent oracle remains the source of academic evaluation truth. A
runtime grounding status is still only a separate observed signal. Repeated
runs expose stochastic variation; they do not claim bitwise-deterministic
model output. Comparing two runs should start with the repository SHA, prompt
hash, case-set hash, model digest, and B4 dataset revision before comparing
PASS/manual/failure rates. Live comparison remains limited when provider,
Ollama, database/RAG, or metadata dependencies are unavailable.

## B8 runtime policy and reproducibility

The application exposes optional B8 settings for a whole-turn monotonic
deadline, phase-specific output caps, and phase-specific thinking policy. They
are unset/model-default by default, so this checkpoint does not change normal
Qwen behavior. The API composition and this live runner use the same typed
policy mapping when values are explicitly configured.

The orchestrator checks the deadline before each generation and tool
execution, passes the remaining time to the provider boundary when available,
and preserves completed Planning results on expiry. This is a soft boundary
for the synchronous stack: an operation already blocking in a provider or
tool cannot be forcibly cancelled by the orchestrator. A length/incomplete
provider response is rendered through the deterministic fallback.

The B5 manifest keeps output-cap fields explicitly configured or unavailable
keeps the whole-turn deadline explicitly configured or unavailable, and reports
`model-default` or a phase-specific thinking policy. Do not compare
live quality or latency after enabling a new policy without retaining the
manifest, prompt hash, model identity, and B4 dataset revision. No live B8
Qwen benchmark is available in the repository's current offline verification.

## B6 partial tool-batch recovery

The orchestrator validates every requested tool call independently, but runs a
security preflight over the complete batch first. Ordinary argument errors are
recorded as sanitized `rejected` executions; valid sibling calls still run in
the model's request order when the remaining execution budget allows the
validated subset. Invalid course-code shapes and schema failures do not create
academic facts. Unknown tools and repeated calls remain bounded rejections and
are not treated as repairable argument errors.

After an ordinary validation error, the provider receives a bounded tool-result
message identifying only the failed call and may receive one targeted repair
generation for the entire user turn. Successful calls are tracked by canonical
tool name and validated arguments, so a repair cannot execute the same request
again. The existing maximum of three tool rounds and five tool executions still
applies; a repair is not a new budget category. Security-critical trusted
context attempts reject the entire batch, trigger no repair, and preserve only
results from earlier completed rounds.

Evaluation reports retain the existing B2/B5 report shapes. Requested and
rejected arguments use allowlists and recursively redact trusted-context keys,
including nested values. A repair generation is visible as an additional
provider generation/latency entry, while tool execution and round counts remain
separately measured. Partial facts remain independently evaluated; an error or
repair does not turn unavailable academic information into a negative decision.

## B9 usage metrics and context diagnostics

Each recorded generation may include `generation_usage` with two deliberately
separate sections:

- `provider_usage`: actual Ollama-reported prompt/output counts and timing;
- `estimated_context`: a pre-generation character heuristic with its
  uncertainty and configured output reserve.

Ollama duration values are retained in nanoseconds and derived milliseconds
are labeled separately. Missing or malformed provider fields are reported as
unavailable; they are never replaced with zero. Low usage is not an academic
correctness result and must not be interpreted as one.

The optional B9 context policy is controlled by:

- `ADVISOR_CONTEXT_BUDGET_MODE=off` (default), `diagnostic`, or `enforce`;
- `ADVISOR_CONTEXT_RESERVED_OUTPUT_TOKENS`;
- `ADVISOR_CONTEXT_MAX_EVIDENCE_CHARS`.

Diagnostic mode does not modify requests. Enforcement is opt-in and may
compact only typed optional documentary excerpts or nonessential assistant
history. Source IDs and page attribution are retained, and truncation/omission
is explicit. Trusted system instructions, student scope, tool definitions,
Planning decisions, approval/review qualifiers, uncertainty, citations, and
logical prerequisite expressions are preserved. If essential context cannot
fit, the application uses its deterministic fallback and does not start a
provider generation.

The manifest records context-policy settings and aggregate usage metrics
additively. Per-generation records contain no raw prompt, retrieved text,
transcript, secret, or student identifier. The independent B2 oracle remains a
separate evaluation dimension.

The estimator is intentionally not an exact Qwen tokenizer. Only a live
provider response can establish actual prompt token usage or reproduce a real
context-overflow condition. Ollama must be available before making latency,
quality, or enforcement-default decisions.

## Diagnostic options and timing (closure iteration)

* `--capture-model-answer` (default **off**): adds `answer_capture` to every case: the redacted
  (student id, GPA and credit totals), reasoning-stripped (`<think>`/`<thinking>`/`<reasoning>`/`<thought>`,
  closed or not), 2,000-character-bounded copy of the raw pre-guard answer, the post-guard answer, the
  grounding issues and `fallback_applied`. Provider "thinking" metadata is never read. Implemented in
  `answer_capture.py`; with the flag off the field is exactly `{"enabled": false}`.
* Lazy discovery: the vector search and eligibility probes of `_discover` run only when a selected case
  declares `requires` or uses a `{{...}}` placeholder (`_discovery_needs`). Skipped discovery is reported
  as `rag_reason: discovery_not_required_by_selected_cases` and is not listed as an unavailable dependency.
* Timing: `timing_ms` per run and `latency_breakdown_ms` per case (see the live-testing checklist).
* `test_condition` fault injection is not implemented by the live runner; see
  `docs/planning/EVALUATION_CASE_MATRIX.md`.
