# Latency Analysis and Optimization Plan

Code-evidenced analysis (no live timing was available on the development machine). The new report fields make the
numbers measurable on the live machine without any other change.

## Stages of one evaluation run and one advisor turn

| Stage | Where | Cost driver | Evidence / measurement |
|---|---|---|---|
| App startup | `TestClient(create_app())` | imports, settings, DB pool | `timing_ms.app_startup` |
| Discovery (was: always) | `_discover` | **vector search loads BGE-M3** (lazy provider, first search), DB round trip, up to N eligibility probes | **removed** unless a selected case needs it; `timing_ms.discovery.*` |
| Provider metadata | `collect_provider_metadata` | one Ollama request | `timing_ms.provider_metadata` |
| Per-case setup | `_run_case` | `build_advisor_application`, DB session | `latency_breakdown_ms.setup` |
| Generation 1 (tool selection) | Ollama | model load (`load_duration`), prompt eval (system prompt ~6 KB + tool schemas), decode, optional thinking tokens | `provider_call_latencies_ms`, `generation_usage` |
| Tool execution | `ToolRegistry` | pure Python Planning; RAG search only if requested | inside `orchestration_tools_render_guard` |
| Generation 2 (final) | Ollama | repeats prompt eval with the tool results appended | same fields |
| Render + guard | `render_advisor_response`, `protect_advisor_text` | string processing (milliseconds) | inside `orchestration_tools_render_guard` |

Expected dominant cost: the two sequential Ollama generations of a tool turn (model load on the first call, then
prompt evaluation + decode). Planning, rendering and grounding are cheap; the fixed per-run cost that was removable
was the discovery vector search.

## Done in this iteration

* Lazy discovery (no embedding-model load, no DB search, no probes unless required). Production routing is unchanged.
* Timing fields so every future report shows the split between startup, discovery, setup, provider generation and the
  orchestration/tool/render/guard remainder.

## Proposed, not applied (each changes behavior or needs a decision)

1. **Skip the final generation when every tool succeeded and the deterministic verdict already covers the answer.** The
   student-visible text is rendered from trusted results; model prose contributes only allow-listed phrases. Saves one
   full generation per turn. Trade-off: removes the model's chance to add "Additional guidance" and removes the
   grounding observation signal on model prose. Owner decision plus an A/B using `generation_usage`.
2. **Thinking policy.** `advisor_*_thinking` default to `MODEL_DEFAULT`; reasoning tokens inflate decode time. Measure
   `eval_count`/`eval_duration` with thinking off for the tool-selection phase before changing (non-default thinking
   policies require owner approval).
3. **Ollama `keep_alive`.** Not configurable in this repository; the default idle unload means a cold `load_duration` after
   idle gaps. Set it on the Ollama side for evaluation sessions or add a setting.
4. **Trim the system prompt/tool schemas** only if `prompt_eval_count` dominates; the prompt is ~1.5k tokens and is repeated in
   both generations.
5. **Reuse one retriever/embedder per run.** The embedder is already process-wide and lazy; per-case cost is a DB session only.

Correctness is not traded for latency anywhere above: items 1 and 2 require an explicit decision and a before/after check
against B10-001/B10-004 behavior.
