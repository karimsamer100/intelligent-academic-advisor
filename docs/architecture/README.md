# How the advisor works

```text
Student -> React app -> FastAPI -> Orchestrator -> LLM picks tools
                                       |
                                       +-> Planning Engine   academic decisions, no LLM
                                       +-> RAG (pgvector)    quotes from the official documents
                                       +-> Student record    from the student's own SIS import
                                       |
                                 answer built by the backend -> student -> (optional) human advisor
```

**The one rule: the LLM never decides anything academic.** It understands the question, picks tools and helps with
wording. The decision always comes from the Planning Engine, and missing data gives "needs advisor review", not a guess.

## One chat turn

1. The student's identity, regulation, program, GPA and history come from the server, never from the message or the
   model. A tool call that tries to set them is refused.
2. If the question names a course instead of a code, the backend adds the matching codes as a note.
3. The model picks tools: at most 3 rounds and 5 tool runs per turn, plus one repair attempt for a malformed call.
4. The tools run the real Planning Engine or document search.
5. The backend writes the answer from the tool results and returns it with its verdicts, sources and review flags.

| Tool | Answers |
|---|---|
| `check_course_eligibility` | Can this student take this course? |
| `check_semester_basket` | Do these courses work together next term? |
| `degree_audit` | What is done and what is left? |
| `get_course_information` | Credits and prerequisites of a course |
| `search_official_documents` | What do the bylaws say? |

The plan board, degree progress and student summary use the Planning Engine directly, without an LLM.

## How the text is written

| Setting | Effect |
|---|---|
| `ADVISOR_RESPONSE_MODE=template` | Fixed wording built from the results (code default) |
| `ADVISOR_RESPONSE_MODE=composed` | More natural wording: the model only chooses and orders approved phrases (used for demos and deployment) |
| `ADVISOR_RESPONSE_MODE=composed_shadow` | Tries `composed`, records it, still shows `template` |
| `ADVISOR_RAG_SUMMARY=on` | Short summary of the quoted documents, shown only if it passes every check |

Any failed check falls back to the fixed wording or the plain quotes. Important topics (withdrawal, dismissal, failing,
graduation, attendance, fees) always show the quoted text, never a summary. Answers follow the question's language:
English, Arabic, Egyptian Arabic, or both when mixed; course codes stay as they are.

## When something goes wrong

| Case | What the student sees |
|---|---|
| Course not in their program | "Check the code", not "not eligible" |
| Malformed course code | Asked for a valid code |
| Academic data incomplete | Uncertainty kept, advisor review suggested |
| Tool or document search failed | A clear failure; never read as a negative academic result |
| Nothing found in the documents | "No evidence found", which does not mean "no such rule" |
| Model slow or unavailable | Planning results already computed are still shown |

Error codes, stack traces, paths and student identifiers never appear in the answer text.

## Limits and tuning

| Setting | Default | Notes |
|---|---|---|
| `ADVISOR_TURN_TIMEOUT_SECONDS` | 50 | Below the web app's 60 s. No new model or tool call starts after it; a call already running is not interrupted |
| `ADVISOR_*_MAX_TOKENS` | unset | Output cap per phase. A cap cannot cut a Planning result |
| `ADVISOR_*_THINKING` | `model-default` | Or `enabled` / `disabled` |
| `ADVISOR_CONTEXT_BUDGET_MODE` | `off` | `diagnostic` only measures; `enforce` trims optional evidence, never Planning results |

Measure on the real model before changing the last three. Every setting is in `.env.example`.

## Boundaries in the code

`API route -> service -> repository / RAG / Planning`. The Planning Engine knows nothing about FastAPI, PostgreSQL,
RAG or the LLM. The LLM sits behind `LLMService`, so Gemini and Ollama are interchangeable. Results always carry
`authoritative: false`, because the data runs in development mode (see [`data/README.md`](../../data/README.md)).
