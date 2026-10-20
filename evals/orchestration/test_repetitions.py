"""Offline tests for repeated live-evaluation aggregation."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from app.planning.domain.version import DatasetVersion

import live_eval
from live_eval import _blocked_payload, aggregate_repetition_results


def _result(
    case_id: str,
    repetition_index: int,
    *,
    status: str,
    classification: str,
    guard_classification: str | None = None,
    latency_ms: float = 10.0,
    generation_latencies: list[float] | None = None,
    provider_failure: bool = False,
) -> dict[str, object]:
    return {
        "case_id": case_id,
        "repetition_index": repetition_index,
        "status": status,
        "latency_ms": latency_ms,
        "provider_call_latencies_ms": generation_latencies or [latency_ms],
        "provider_error": {"type": "ProviderUnavailableError"}
        if provider_failure
        else None,
        "independent_evaluation": {
            "classification": classification,
            "guard_classification": guard_classification,
        },
    }


def test_repetition_aggregate_keeps_pass_fail_and_unverified_denominators_separate() -> (
    None
):
    summary = aggregate_repetition_results(
        [
            _result("case-a", 1, status="PASS", classification="PASS"),
            _result("case-a", 2, status="FAIL", classification="FACTUALLY_WRONG"),
            _result(
                "case-a",
                3,
                status="NEEDS_MANUAL_REVIEW",
                classification="STRUCTURALLY_CONSISTENT_BUT_NARRATIVE_UNVERIFIED",
                guard_classification="GUARD_MISSED",
                generation_latencies=[4.0, 8.0],
            ),
        ],
        repetitions_per_case=3,
    )

    assert summary["attempted_repetitions"] == 3
    assert summary["pass_count"] == 1
    assert summary["pass_rate"] == 1 / 3
    assert summary["fail_count"] == 1
    assert summary["fail_rate"] == 1 / 3
    assert summary["manual_review_or_unverified_count"] == 1
    assert summary["guard_miss_count"] == 1
    assert summary["pass_at_one"] == {"count": 1, "denominator": 1, "rate": 1.0}
    assert summary["pass_at_all"] == {"count": 0, "denominator": 1, "rate": 0.0}
    assert summary["varying_case_count"] == 1
    assert summary["latency_distribution"]["count"] == 3
    assert summary["generation_latency_distribution"]["count"] == 4


def test_blocked_and_skipped_repetitions_are_reported_and_excluded_from_rates() -> None:
    summary = aggregate_repetition_results(
        [
            _result("partial", 1, status="PASS", classification="PASS"),
            _result(
                "partial", 2, status="SKIPPED", classification="NEEDS_MANUAL_REVIEW"
            ),
            _result(
                "partial",
                3,
                status="BLOCKED",
                classification="NEEDS_MANUAL_REVIEW",
                provider_failure=True,
            ),
            _result("complete", 1, status="PASS", classification="PASS"),
            _result("complete", 2, status="PASS", classification="PASS"),
            _result("complete", 3, status="PASS", classification="PASS"),
        ],
        repetitions_per_case=3,
    )

    assert summary["attempted_repetitions"] == 4
    assert summary["blocked_repetitions"] == 1
    assert summary["skipped_repetitions"] == 1
    assert summary["provider_failure_count"] == 1
    assert summary["pass_rate"] == 4 / 4
    assert summary["pass_at_one"] == {"count": 1, "denominator": 1, "rate": 1.0}
    assert summary["pass_at_all"] == {"count": 1, "denominator": 1, "rate": 1.0}
    assert summary["incomplete_case_groups"] == 1


def test_blocked_payload_records_each_requested_repetition_and_manifest_limits() -> (
    None
):
    payload = _blocked_payload(
        [{"id": "blocked-case", "prompt": "Can I take CSE221?"}],
        "ollama unavailable",
        repetitions_per_case=3,
        case_schema_version="orchestration-eval-v3",
    )

    assert len(payload["cases"]) == 3
    assert [case["repetition_index"] for case in payload["cases"]] == [1, 2, 3]
    assert payload["manifest"]["cases"]["repetitions_per_case"] == 3
    assert payload["summary"]["repetitions"]["blocked_repetitions"] == 3


def test_run_evaluation_records_repetitions_and_single_metadata_probe(
    monkeypatch,
) -> None:
    cases_path = Path("unused-cases.json")

    settings = SimpleNamespace(
        llm_model="qwen-test",
        llm_num_ctx=8192,
        advisor_turn_timeout_seconds=45.0,
        advisor_tool_selection_thinking="disabled",
        advisor_repair_thinking="enabled",
        advisor_final_thinking="model-default",
        advisor_tool_selection_max_tokens=128,
        advisor_repair_max_tokens=256,
        advisor_final_max_tokens=512,
    )
    static_dependencies = SimpleNamespace(
        academic_data=SimpleNamespace(
            source_mode="NORMALIZED_DEVELOPMENT",
            dataset_version=DatasetVersion(
                version="academic-data-normalized-development",
                source="normalized",
                revision="d" * 64,
            ),
        )
    )
    discovery = live_eval.Discovery(
        student_id="private-student",
        regulation=2018,
        program="CS",
        course_codes=("CSE221",),
        eligibility_course="CSE221",
        review_course=None,
        student_count=1,
        valid_student_count=1,
        rag_available=True,
        rag_reason="evidence_available",
    )

    class FakeClient:
        def __init__(self, _app) -> None:
            self.app = object()

        def __enter__(self):
            return self

        def __exit__(self, *_args) -> None:
            return None

    class MetadataProvider:
        calls = 0

        def get_model_metadata(self) -> dict[str, object]:
            self.calls += 1
            return {
                "model_name": "qwen-test",
                "digest": "sha256:eval",
                "runtime_version": "0.12.0",
                "unavailable": [],
            }

    metadata_provider = MetadataProvider()
    run_indices: list[int] = []

    def fake_run_case(**kwargs):
        repetition_index = kwargs["repetition_index"]
        run_indices.append(repetition_index)
        return _result(
            "case-a",
            repetition_index,
            status="PASS",
            classification="PASS",
        ) | {
            "prompt_hashes": ["e" * 64],
            "actual_response_models": ["qwen-test"],
            "generation_settings": {"temperature": [None], "max_tokens": [None]},
        }

    monkeypatch.setattr(live_eval, "TestClient", FakeClient)
    monkeypatch.setattr(
        live_eval,
        "_load_case_bundle",
        lambda _path: (
            "orchestration-eval-test-v1",
            [{"id": "case-a", "prompt": "Can I take CSE221?"}],
        ),
    )
    monkeypatch.setattr(live_eval, "create_app", lambda: object())
    monkeypatch.setattr(live_eval, "get_settings", lambda: settings)
    monkeypatch.setattr(
        live_eval,
        "get_advisor_static_dependencies",
        lambda _request: static_dependencies,
    )
    monkeypatch.setattr(live_eval, "_discover", lambda **_kwargs: discovery)
    monkeypatch.setattr(
        live_eval,
        "get_llm_provider",
        lambda _request: metadata_provider,
    )
    monkeypatch.setattr(live_eval, "_run_case", fake_run_case)
    monkeypatch.setattr(live_eval, "_repository_root", lambda: None)

    payload = live_eval.run_evaluation(cases_path, repetitions=3)

    assert run_indices == [1, 2, 3]
    assert metadata_provider.calls == 1
    assert payload["manifest"]["cases"]["repetitions_per_case"] == 3
    assert payload["manifest"]["model"]["ollama_digest"]["value"] == "sha256:eval"
    assert payload["manifest"]["academic_data"]["revision"] == "d" * 64
    assert payload["manifest"]["model"]["turn_timeout_seconds"]["value"] == 45.0
    assert payload["manifest"]["model"]["thinking_policy"]["value"] == (
        "advisor_tool_selection_thinking=disabled;"
        "advisor_repair_thinking=enabled;"
        "advisor_final_thinking=model-default"
    )
    assert payload["manifest"]["model"]["generation_caps"][
        "tool_selection_max_tokens"
    ]["value"] == 128
    assert payload["summary"]["repetitions"]["pass_at_all"]["rate"] == 1.0
