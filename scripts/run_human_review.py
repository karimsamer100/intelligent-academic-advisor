"""Run the human-review question pack against the real chat API and write a Markdown report.

    python scripts/run_human_review.py --provider gemini --mode composed
    python scripts/run_human_review.py --provider ollama --mode template --ids REV-01 REV-09
    python scripts/run_human_review.py --list

This makes LIVE model calls (the point of the tool) when the provider is a real
LLM.  It drives ``POST /api/v1/chat`` through an in-process ``TestClient``, so
the exact production request path (sessions, history, tools, composition) is
exercised.  Backend runtime code is not modified.  The student is bound per
scenario through the same dependency the API uses for identity.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_QUESTIONS = ROOT / "evals" / "human_review_questions.json"
DEFAULT_STUDENTS = ROOT / "evals" / "academic" / "synthetic_students.json"
DEFAULT_OUT_DIR = ROOT / "evals" / "human_review_reports"
MODES = ("template", "composed_shadow", "composed")


def load_questions(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data["questions"] if isinstance(data, dict) else data
    seen: set[str] = set()
    for item in items:
        for key in ("id", "student_id", "turns"):
            if key not in item:
                raise SystemExit(f"question {item.get('id', '?')}: missing '{key}'")
        if not item["turns"] or not all(isinstance(t, str) and t.strip() for t in item["turns"]):
            raise SystemExit(f"question {item['id']}: 'turns' must be non-empty strings")
        if item["id"] in seen:
            raise SystemExit(f"duplicate question id {item['id']}")
        seen.add(item["id"])
    return items


def _md_quote(text: str) -> str:
    return "\n".join(f"> {line}" if line else ">" for line in text.splitlines()) or ">"


def render_turn(index: int, prompt: str, result: dict[str, Any]) -> str:
    lines = [f"**Turn {index}**", "", "**Student:**", "", _md_quote(prompt), ""]
    if result.get("error"):
        lines += [f"**ERROR:** `{result['error']}`", ""]
        return "\n".join(lines)
    lines += ["**Advisor:**", "", _md_quote(result["answer"]), ""]
    lines.append("| Field | Value |")
    lines.append("|---|---|")
    for key, value in result["meta"].items():
        lines.append(f"| {key} | {value} |")
    verdicts = result.get("verdicts") or []
    if verdicts:
        lines += ["", "<details><summary>Verdicts</summary>", ""]
        for v in verdicts:
            subject = v.get("course_code") or v.get("source_tool")
            lines.append(f"- `{v.get('kind')}` ({subject}): {v.get('headline')}")
        lines += ["", "</details>"]
    lines.append("")
    return "\n".join(lines)


def build_report(
    *, entries: list[dict[str, Any]], provider: str, mode: str, started: datetime
) -> str:
    out = [
        "# Human review report",
        "",
        f"- Generated: {started.strftime('%Y-%m-%d %H:%M:%S')}",
        f"- Provider: `{provider}`  |  Response mode: `{mode}`",
        f"- Questions: {len(entries)}",
        "",
        "## Summary",
        "",
        "| ID | Title | Student | Turns | Tools | Review flag | Latency (s) | Status |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for e in entries:
        out.append(
            f"| {e['id']} | {e['title']} | {e['student_id']} | {len(e['turns'])} | "
            f"{', '.join(e['tools']) or '-'} | {e['review']} | {e['latency']:.1f} | {e['status']} |"
        )
    out += ["", "---", ""]
    for e in entries:
        out += [
            f"## {e['id']} — {e['title']}",
            "",
            f"- **Category:** {e['category']}  |  **Student:** `{e['student_id']}`",
            f"- **What to check:** {e['what_to_check']}",
            "",
        ]
        for i, (prompt, result) in enumerate(zip(e["prompts"], e["turns"]), start=1):
            out.append(render_turn(i, prompt, result))
        out += [
            "**Reviewer verdict:** ☐ good  ☐ acceptable  ☐ bad    **Notes:** ",
            "",
            "---",
            "",
        ]
    return "\n".join(out)


def run_question(client: Any, deps: Any, item: dict[str, Any]) -> dict[str, Any]:
    student = item["student_id"]
    client.app.dependency_overrides[deps.get_current_student_id] = lambda: student
    session_id: str | None = None
    turns: list[dict[str, Any]] = []
    tools: list[str] = []
    review = False
    status = "ok"
    started = time.perf_counter()
    for prompt in item["turns"]:
        body: dict[str, Any] = {"message": prompt}
        if session_id:
            body["session_id"] = session_id
        try:
            response = client.post("/api/v1/chat", json=body)
        except Exception as exc:  # noqa: BLE001 - keep the report going
            turns.append({"error": f"{type(exc).__name__}"})
            status = "error"
            break
        if response.status_code != 200:
            try:
                detail = response.json().get("error", {}).get("code", response.text[:120])
            except Exception:  # noqa: BLE001
                detail = response.text[:120]
            turns.append({"error": f"HTTP {response.status_code} {detail}"})
            status = "error"
            break
        data = response.json()
        session_id = data["session_id"]
        meta: dict[str, Any] = {
            "turn_status": data["turn_status"],
            "language": data["language"],
            "requires_human_review": data["requires_human_review"],
            "grounding_status": data["grounding_status"],
        }
        if data.get("rag_summary"):
            summary = data["rag_summary"]
            meta["rag_summary"] = summary.get("status", "-") + (
                f" ({summary['fallback_reason']})" if summary.get("fallback_reason") else ""
            )
        detail_resp = client.get(f"/api/v1/chat/sessions/{session_id}")
        if detail_resp.status_code == 200:
            stored = next(
                (t for t in detail_resp.json()["turns"] if t["turn_index"] == data["turn_index"]),
                None,
            )
            if stored:
                meta["tools_used"] = ", ".join(stored["tools_used"]) or "-"
                meta["response_mode"] = stored["response_mode"]
                meta["composition_status"] = stored["composition_status"] or "-"
                if stored["composition_status"] == "FALLBACK" and data.get("composition_fallback_reason"):
                    meta["composition_status"] += f" ({data['composition_fallback_reason']})"
                meta["citations"] = len(stored["citations"])
                for tool in stored["tools_used"]:
                    if tool not in tools:
                        tools.append(tool)
        review = review or bool(data["requires_human_review"])
        if data["turn_status"] != "completed":
            status = "failed-turn"
        turns.append({"answer": data["answer"], "meta": meta, "verdicts": data["verdicts"]})
    return {
        "id": item["id"],
        "title": item.get("title", ""),
        "category": item.get("category", ""),
        "student_id": student,
        "what_to_check": item.get("what_to_check", ""),
        "prompts": item["turns"],
        "turns": turns,
        "tools": tools,
        "review": "yes" if review else "no",
        "latency": time.perf_counter() - started,
        "status": status,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--provider", choices=["ollama", "gemini"], default=None,
                        help="LLM provider (default: from .env / environment)")
    parser.add_argument("--mode", choices=MODES, default=None,
                        help="ADVISOR_RESPONSE_MODE (default: from .env / environment)")
    parser.add_argument("--questions", type=Path, default=DEFAULT_QUESTIONS)
    parser.add_argument("--students", type=Path, default=DEFAULT_STUDENTS,
                        help="student data file bound for the run")
    parser.add_argument("--ids", nargs="+", default=None, help="run only these question ids")
    parser.add_argument("--out", type=Path, default=None, help="output .md path")
    parser.add_argument("--sleep", type=float, default=0.0, metavar="SECONDS",
                        help="pause between questions (avoids provider rate limits)")
    parser.add_argument("--list", action="store_true", help="list questions and exit (no model calls)")
    args = parser.parse_args(argv)

    questions = load_questions(args.questions)
    if args.list:
        for q in questions:
            print(f"{q['id']}  [{q.get('category', '')}]  {q['student_id']}  {len(q['turns'])} turn(s)  {q.get('title', '')}")
        return 0
    if args.ids:
        wanted = set(args.ids)
        missing = wanted - {q["id"] for q in questions}
        if missing:
            raise SystemExit(f"unknown question ids: {sorted(missing)}")
        questions = [q for q in questions if q["id"] in wanted]

    # Environment must be set before the app settings are first read.
    os.environ["APP_ENV"] = "development"
    os.environ["STUDENT_DATA_PATH"] = str(args.students.resolve())
    os.environ.setdefault("DEV_STUDENT_ID", questions[0]["student_id"])
    if args.provider:
        os.environ["LLM_PROVIDER"] = args.provider
    if args.mode:
        os.environ["ADVISOR_RESPONSE_MODE"] = args.mode
    sys.path.insert(0, str(ROOT / "backend"))

    from fastapi.testclient import TestClient

    import app.api.deps as deps
    from app.core.config import get_settings
    from app.main import create_app

    settings = get_settings()
    provider, mode = settings.llm_provider, settings.advisor_response_mode
    started = datetime.now()
    print(f"provider={provider} mode={mode} questions={len(questions)}", flush=True)

    entries: list[dict[str, Any]] = []
    with TestClient(create_app()) as client:
        for q in questions:
            print(f"  {q['id']} ...", end=" ", flush=True)
            entry = run_question(client, deps, q)
            entries.append(entry)
            print(f"{entry['status']} ({entry['latency']:.1f}s)", flush=True)
            if args.sleep > 0 and q is not questions[-1]:
                time.sleep(args.sleep)

    report = build_report(entries=entries, provider=provider, mode=mode, started=started)
    out = args.out or DEFAULT_OUT_DIR / f"review_{provider}_{mode}_{started:%Y%m%d_%H%M%S}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")
    print(f"report written: {out}")
    return 0 if all(e["status"] == "ok" for e in entries) else 1


if __name__ == "__main__":
    raise SystemExit(main())
