# Project Decisions

> Canonical project-wide decisions.  
> Any developer or AI working on the project should follow these decisions unless the team explicitly changes them.

**Last updated:** 2026-12-23

## 1. Product

- Project name: **Local Intelligent Academic Advisor**
- Primary scope: **Academic Advising**
- Secondary scope: **Selected Student Affairs informational Q&A**
- Initial academic scope: **Regulations 2018 and 2023**
- Interface: **Web application**
- Languages: **Arabic and English**
- LLM deployment: **Local / self-hosted**
- Human advisor escalation: planned for exceptional, unresolved, or unsupported cases

## 2. Core Architecture

```text
LLM                  → understands and communicates
Planning Engine      → computes academic decisions
Structured Data      → contains computational academic truth
RAG                  → retrieves official textual evidence
Student Context      → provides trusted student state
Orchestrator         → coordinates the components
Human Advisor        → handles unresolved / exceptional cases
```

### Locked rules

- The LLM is **not** the academic authority.
- Planning decisions must come from deterministic Planning logic.
- RAG must not become a hidden Planning Engine.
- Tool wrappers must remain thin adapters over existing services.
- Trusted student facts must not be controlled by the LLM.
- Unknown / conflicting academic truth must fail closed rather than be guessed.
- Regulation 2018 and Regulation 2023 remain explicitly separated.
- Provenance must be preserved for critical academic decisions.

## 3. Official Sources and Data

- Original official documents remain the source of truth.
- Structured verified data is used for computation.
- RAG data is used for textual retrieval/evidence.
- Source verification is not the same as academic approval.
- Unresolved/unapproved critical rules must not silently drive authoritative decisions.
- Missing data must not silently become false.
- Recommended semester, actual offering, and eligibility are separate concepts.

For detailed academic semantics, use:

```text
docs/planning/Planning_Domain_Semantics_Decisions_v2.md
```

## 4. Backend / Database

Locked stack:

- Python + FastAPI
- PostgreSQL
- pgvector
- SQLAlchemy
- Alembic
- Docker Compose
- environment-based configuration
- no committed secrets

## 5. RAG

Locked/current decisions:

- official PDFs / approved documents
- source/page provenance preserved
- local embeddings
- current embedding model: `BAAI/bge-m3`
- embedding dimension: 1024
- PostgreSQL + pgvector persistence
- trusted regulation/program scope overrides assumptions from query text
- empty applicability scope means general/wildcard within the other known dimensions
- LLM-facing RAG tool does not control student ID, regulation, program, or language
- no arbitrary fixed similarity threshold without evaluation evidence
- RAG returns evidence; it does not compute academic eligibility/planning truth

## 6. Local LLM

### Runtime

Locked runtime:

```text
Ollama
```

### Model status

Validated development candidate:

```text
qwen3.5:4b-q4_K_M
```

Original stronger target retained:

```text
qwen3.5:9b-q4_K_M
```

The 4B model is validated for development but has **not** permanently replaced 9B.

Gemini (decided 2026-12-11): a `GeminiProvider` sits behind the same `LLMService` boundary. It is used
for development and testing with **synthetic students only**. Real student data goes to a local model
unless the faculty approves otherwise (see `docs/deployment.md`, Data and privacy).

Final model choice should consider:

- grounded final-answer quality
- latency
- hardware availability
- tool reliability
- Arabic/English quality

### Generation behavior

Current decisions:

```text
Normal generation      → model default thinking
Structured generation  → think=false
Default context         → LLM_NUM_CTX=8192
```

Context size remains configurable.

### Architecture

Keep provider-neutral boundaries:

```text
LLMService
  ↓
LLMProvider
  ↓
OllamaProvider
```

No LangChain/LangGraph or agent framework is required.

## 7. Initial Tool Set

Current set (5 tools):

```text
check_course_eligibility
check_semester_basket
degree_audit
get_course_information
search_official_documents
```

Before the model runs, the backend adds a catalog lookup note when the question names a course
instead of a code (e.g. "مشروع التخرج" → CSE392/CSE493/CSE494). It only names codes; it never decides.

Do not add tools without a product need.

Current trust rule:

- user/model may provide request-specific text such as course code or RAG query;
- regulation, program, academic history, GPA, earned credits and identity come from trusted backend context.

## 8. Student Data

Students import their own record by pasting the SIS "My Profile" page (decided 2026-12-11). The parser
keeps whitelisted academic fields only, refuses another student's record and never stores the raw text.
Imported records live in PostgreSQL behind the `StudentRepository` boundary
(`ImportedRecordStudentRepository`); the JSON repository stays for tests and development.

Chats, imported records and review cases use PostgreSQL in any shared deployment
(`*_STORE_BACKEND=postgres`).

## 9. Planning

Planning Engine remains deterministic and independent from:

- LLM provider/runtime
- RAG internals
- FastAPI routing
- PostgreSQL-specific details

Current Planning implementation is substantially complete.

Do not add Planning generality/features merely because they are possible. New Planning work should be driven by an actual product/integration need.

## 9b. Academic Rule Coverage Contract (locked 2026-11-29)

- A missing prerequisite/corequisite row, an empty array and a null `*_text` field never mean "no rules"
  (Planning Domain Semantics 23.2 stays locked).
- Rule completeness is recorded explicitly per course and relation kind in `rule_coverage.json`:
  `COMPLETE_WITH_RULES`, `COMPLETE_NO_RULES`, `INCOMPLETE`, `UNKNOWN`, `UNSUPPORTED`. Prerequisite and
  corequisite coverage are independent. Completeness, verification and approval are separate axes.
- `COMPLETE_NO_RULES` exists only after a recorded, evidenced human source review (reviewer, real date,
  source and page); the pipeline never derives it and never approves anything.
- Authoritative (`VERIFIED_AUTHORITATIVE`) decisions require explicit, approved coverage for both
  prerequisites and corequisites; development mode keeps the pinned legacy behavior.
- The Foundation pipeline sources are tracked (whitelist in `.gitignore`); generated outputs, source PDFs and
  RAG corpora are not. Reproducibility is proven only from the Git index or committed HEAD, never the
  working tree.
- Details: `data/academic_foundation/docs/ACADEMIC_RULE_COVERAGE.md`.

## 10. Current Development Order

Done by 2026-12-19: grounded advisor flow, chat API and persistence, React frontend (EN/AR) wired to the
real API, SIS import, advisor review cases with reply threads, Semester Plan board, per-group degree
progress, CI (backend on PostgreSQL, frontend tests and build).

Next, in order:

```text
1. Academic data approval (rule coverage, conflicts, credit-load rules, missing courses)
2. Planning features that depend on approved data (candidates, ranking, multi-term, what-if)
3. Evaluation report and defense material
```

## 11. Evaluation

Separate evaluation layers:

- deterministic Planning/unit/regression tests
- RAG retrieval/calibration tests
- live LLM capability/runtime evaluation
- end-to-end grounded advisor-response evaluation after orchestration exists

Do not claim end-to-end LLM answer quality from tool-selection tests alone.

Live LLM tests must remain separate from normal CI because normal CI must not require a remote GPU/Ollama host.

## 12. Deferred High-Value Enhancements

Preserve for later consideration:

- **Computed / Cited / Escalated** answer principle
- deterministic decision cards
- Planning provenance linked to exact official evidence
- plain-RAG baseline comparison
- unlock-path / "why not?" explanations
- critical-path analysis
- advisor escalation packets
- claim/faithfulness guard
- Arabic/Arabizi evaluation expansion

Do not implement them before the core end-to-end advisor flow unless they become necessary to that flow.

## 13. Explicit Non-Goals for Now

Do not add without a concrete requirement:

- microservices
- Kubernetes
- message queues
- extra databases
- agent frameworks
- GraphRAG
- fine-tuning/LoRA
- large monitoring stacks
- real SIS integration
- SSO
- voice
- mobile application

## 14. Security / Privacy

- Keep the project local/self-hosted.
- Do not commit `.env`, passwords, tokens, or private network addresses.
- Student identity and academic facts must be enforced server-side.
- Normal student ↔ AI conversation history must not automatically become visible to a human advisor.
- Human escalation should use a concise academic case summary rather than exposing the full private chat by default.

## 15. Current Known Unresolved Items

Do not guess these:

- Regulation-2018 `R18-016` Faculty-requirement membership/sign-off
- exact live term offerings
- unresolved academic conflicts in the dataset
- exact additional/current zero-credit requirements where not verified
- UEL exceptional progression rules
- final model choice between the validated 4B path and stronger 9B target
- final authentication implementation (today: demo accounts with signed tokens; university SSO later)
