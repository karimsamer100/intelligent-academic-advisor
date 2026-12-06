"""Real AdvisorOrchestrator loop over GeminiProvider with a mocked HTTP layer."""

from __future__ import annotations

import json
from typing import Any

import httpx

from app.core.config import Settings
from app.llm.providers.gemini import GeminiProvider
from app.orchestration.contracts import AdvisorRequest
from app.orchestration.orchestrator import AdvisorOrchestrator
from app.services.llm_service import LLMService
from tests.orchestration.test_orchestrator import _registry


def _ok(parts: list[dict[str, Any]]) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": "STOP"}],
            "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5},
        },
    )


def test_tool_call_then_final_answer_through_orchestrator() -> None:
    queue = [
        _ok(
            [
                {
                    "functionCall": {"name": "check_course_eligibility", "args": {"course_code": "CSE341"}},
                    "thoughtSignature": "sig-xyz",
                }
            ]
        ),
        _ok([{"text": "You are eligible for CSE341."}]),
    ]
    bodies: list[dict[str, Any]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return queue.pop(0)

    settings = Settings(
        _env_file=None,
        llm_provider="gemini",
        gemini_api_key="test-key",
        gemini_base_url="https://gemini.test/v1beta",
    )
    provider = GeminiProvider(
        settings, client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    registry, eligibility, _, _ = _registry()

    response = AdvisorOrchestrator(LLMService(provider), registry).respond(
        AdvisorRequest(user_message="Can I take CSE341?", student_id="student-001")
    )

    assert len(bodies) == 2
    assert len(eligibility.calls) == 1
    assert eligibility.calls[0][0].course_code == "CSE341"
    assert [e.status for e in response.tool_executions] == ["executed"]
    # Round 2 must carry the original thought signature and the tool result.
    contents = bodies[1]["contents"]
    model_turn = next(c for c in contents if c["role"] == "model")
    assert model_turn["parts"][0]["thoughtSignature"] == "sig-xyz"
    function_response = contents[-1]["parts"][0]["functionResponse"]
    assert function_response["name"] == "check_course_eligibility"
    assert isinstance(function_response["response"], dict)
    assert {d["name"] for d in bodies[0]["tools"][0]["functionDeclarations"]} == {
        "check_course_eligibility",
        "degree_audit",
        "search_official_documents",
    }
