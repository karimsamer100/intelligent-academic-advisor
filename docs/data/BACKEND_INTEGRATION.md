# Backend Integration Guide

Authoritative/production academic computation must consume **`verified/`**, never
the raw PDFs, workbook, or unapproved `normalized/` records. Development and
offline Planning in this repository are an explicit exception: they select the
tracked `data/academic/normalized/` root with `NORMALIZED_DEVELOPMENT` and
`ExecutionPolicy.development()`, and their results remain non-authoritative.

## Development vs runtime

- `normalized/` is the complete development dataset, including source-verified and blocked records.
- The development package root is configured with `ACADEMIC_DATA_PATH` and defaults to `./data/academic`.
- An external Academic Data Foundation package can be selected explicitly; no normalized/verified fallback is performed.
- `DatasetVersion.version` is the human-readable identity. For normalized development data, `revision` is the canonical content SHA-256; a legacy manifest `source_hash` is not silently reinterpreted.
- `reports/development_dataset.sqlite` is convenient for backend development and exploration.
- `verified/` contains only records with `approval_status = APPROVED` and no active conflict.
- `verified/runtime.sqlite` is the strict runtime SQLite export.

## PostgreSQL

Use `schemas/postgresql.sql` as the reference database structure. For production import, load `verified/source_registry.json` first, followed by:

1. `verified/courses.json`
2. `verified/prerequisites.json`
3. `verified/academic_rules.json`
4. `verified/program_requirements.json`
5. `verified/elective_pools.json`
6. `verified/uel_modules.json`
7. `verified/uel_asu_mapping.json`

Do not import a normalized record into the production Planning Engine merely because it is `SOURCE_VERIFIED` or `integration_ready`; the runtime gate is `APPROVED`.

## Suggested service boundary

The academic-data repository should expose data to the Planning Engine through repository/service functions such as:

- `get_course(course_id)`
- `get_prerequisite_rule(course_id)`
- `get_academic_rules(regulation, program, rule_type)`
- `get_program_requirements(regulation, program)`
- `get_elective_pool(pool_id)`
- `get_course_dependencies(course_id)`

The LLM should never parse these source JSON files directly to make academic decisions. The Planning Engine computes from the verified data; RAG provides textual evidence separately.

## Student-facing academic responses

The advisor orchestrator builds `AdvisorAcademicFacts` only from validated,
successful tool projections. `AdvisorResponse.rendered_verdicts` and the
student-facing `text` are then rendered deterministically from those facts;
the final model candidate is never appended wholesale. A short
`AdvisorResponse.supplementary_explanation` may be preserved only when it
matches the backend's narrow non-academic conversational allowlist. This
optional LLM contribution is labelled as conversational and cannot replace a
Planning result or supply an academic claim. The existing grounding
assessment remains a secondary diagnostic rather than a universal semantic
verifier.

Eligibility and degree-audit results retain their originating tool, decision or
status, authority, review flag, coverage, and provenance. Course-information
prerequisite expressions preserve `AND`, `OR`, and `NOT` structure. RAG output
is labeled as documentary evidence and never becomes an eligibility verdict.
Missing or failed results are rendered as uncertainty, not as proof that a
requirement is absent.

The response language is selected from the original student question: English,
Arabic, Egyptian Arabic for common colloquial markers, or bilingual output for
mixed Arabic/English text. Course codes and other academic identifiers remain
unchanged. Mixed-language supplementary text must contain an accepted phrase
in both English and Arabic; otherwise the deterministic response is used.
