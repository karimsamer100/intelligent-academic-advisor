# Advisor Error and Clarification Handling

The advisor response layer renders operational failures from typed backend
results. It does not ask the language model to explain an error and it does
not turn an unavailable result into an academic decision.

## Language selection

`detect_response_language()` examines the original student question only.
English questions receive English templates, Arabic questions receive either
Modern Standard Arabic or Egyptian Arabic when the deterministic Egyptian
markers are present, and Arabic/Latin mixed questions receive a bilingual
template. Course codes and other canonical identifiers are preserved.

## Error categories

- A well-formed course code absent from the trusted regulation/program scope
  is `COURSE_NOT_FOUND`. The response asks the student to check the code or
  clarify scope; it is not an ineligibility result.
- A malformed course-code shape is `MALFORMED_COURSE_CODE`. B6 may make its
  one bounded repair request; an unresolved request receives a valid-code
  clarification.
- A known operation with missing structured coverage is
  `ACADEMIC_DATA_INCOMPLETE`. The response preserves uncertainty and does not
  infer absent prerequisites, corequisites, or eligibility.
- `TOOL_DATA_UNAVAILABLE`, `TOOL_EXECUTION_FAILED`, and `TOOL_FAILED` produce
  a safe operation-specific failure. They are never treated as a negative
  academic result. Official-document retrieval failures explicitly do not
  prove that a policy or requirement is absent.
- An empty successful document search is represented by the existing RAG
  `NO_EVIDENCE` coverage state. It is different from a retrieval failure and
  is documentary evidence only, never a Planning verdict.
- Provider timeouts and provider failures preserve any already-rendered
  Planning verdicts. With no trusted facts, the response is localized
  uncertainty rather than an invented result.

Unknown structured error codes use a conservative localized fallback. Error
codes, exception text, stack traces, paths, credentials, student identifiers,
and raw model arguments are not copied into student-facing text.

## B6 interaction

The orchestrator performs the B6 security preflight before any call in a
batch. Structured attempts to provide backend-owned student, regulation,
program, scope, GPA, credit, or history fields reject the whole batch and do
not trigger repair. A literal word such as `student_id` inside a free-text RAG
query is not a structured override and remains searchable.

Ordinary invalid calls are recorded independently. Valid sibling calls and
their deterministic Planning facts survive a failed sibling. At most one
targeted repair generation remains available, and the existing three-round
and five-execution limits and duplicate-call protection remain unchanged.

## Academic safety

Planning remains the source of eligibility and degree-audit truth. RAG results
remain documentary evidence. `SOURCE_VERIFIED` is not promoted to
`APPROVED`, and incomplete or unknown data is not converted into a negative
answer. Each tool's authority and review metadata remains attached to its own
result.
