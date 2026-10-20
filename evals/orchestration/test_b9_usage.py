from __future__ import annotations

import json

from app.llm.contracts import GenerationUsage

import live_eval
from manifest import build_run_manifest


def test_usage_diagnostics_keep_provider_counts_separate_from_estimates() -> None:
    usage = GenerationUsage(
        prompt_tokens=42,
        output_tokens=9,
        total_duration_ns=2_500_000,
    )

    serialized = live_eval._safe_generation_usage(usage)
    summary = live_eval.aggregate_usage_metrics(
        [
            {
                "generation_usage": [
                    {
                        "provider_usage": serialized,
                        "estimated_context": {
                            "estimated_input_tokens": 100,
                            "estimated_total_tokens": 228,
                        },
                        "context_decision": {
                            "compaction_attempted": False,
                            "evidence_truncated": False,
                            "overflow_fallback": False,
                        },
                    }
                ]
            }
        ]
    )

    assert serialized["prompt_tokens"] == 42
    assert serialized["total_duration_ns"] == 2_500_000
    assert serialized["total_duration_ms"] == 2.5
    assert summary["actual_prompt_tokens"]["sum"] == 42
    assert summary["actual_output_tokens"]["sum"] == 9
    assert summary["estimated_input_tokens"]["sum"] == 100
    assert summary["estimated_total_context_tokens"]["sum"] == 228
    assert summary["token_estimates_are_not_provider_counts"] is True


def test_missing_usage_and_context_actions_are_reported_without_fabrication() -> None:
    summary = live_eval.aggregate_usage_metrics(
        [
            {
                "generation_usage": [
                    {
                        "provider_usage": {
                            "available": False,
                            "unavailable_reason": "provider_usage_unavailable",
                        },
                        "estimated_context": {
                            "estimated_input_tokens": 90,
                            "estimated_total_tokens": None,
                        },
                        "context_decision": {
                            "compaction_attempted": True,
                            "evidence_truncated": True,
                            "overflow_fallback": False,
                        },
                    },
                    {
                        "provider_usage": {
                            "available": False,
                            "unavailable_reason": "provider_usage_unavailable",
                        },
                        "estimated_context": {
                            "estimated_input_tokens": 120,
                            "estimated_total_tokens": 300,
                        },
                        "context_decision": {
                            "compaction_attempted": False,
                            "evidence_truncated": False,
                            "overflow_fallback": True,
                        },
                    },
                ],
                "context_budget_decisions": [
                    {
                        "compaction_attempted": True,
                        "evidence_truncated": True,
                        "overflow_fallback": False,
                    },
                    {
                        "compaction_attempted": False,
                        "evidence_truncated": False,
                        "overflow_fallback": True,
                    },
                ],
            }
        ]
    )

    assert summary["provider_usage_available_count"] == 0
    assert summary["provider_usage_unavailable_count"] == 2
    assert summary["actual_prompt_tokens"]["count"] == 0
    assert summary["compaction_attempted_count"] == 1
    assert summary["evidence_truncated_count"] == 1
    assert summary["overflow_fallback_count"] == 1


def test_manifest_records_context_policy_and_usage_additively() -> None:
    usage_summary = {
        "generation_count": 1,
        "provider_usage_available_count": 1,
        "token_estimates_are_not_provider_counts": True,
    }
    manifest = build_run_manifest(
        repo_root=None,
        selected_cases=[{"id": "case-a", "prompt": "private student text"}],
        case_schema_version="orchestration-eval-v3",
        repetitions=1,
        started_at="2026-10-19T00:00:00+00:00",
        ended_at="2026-10-19T00:00:01+00:00",
        prompt_version="advisor-system-v7",
        prompt_hashes=["a" * 64],
        configured_model="qwen-test",
        actual_response_models=["qwen-test"],
        provider_metadata={"model_name": "qwen-test", "digest": None},
        dataset_identity={"version": "dev", "non_authoritative": True},
        context_budget={
            "mode": "diagnostic",
            "context_limit_tokens": 8192,
            "reserved_output_tokens": None,
        },
        usage_metrics=usage_summary,
    )

    payload = manifest.to_dict()
    encoded = json.dumps(payload, ensure_ascii=False)

    assert payload["model"]["context_budget"]["mode"]["value"] == "diagnostic"
    assert payload["usage_metrics"] == usage_summary
    assert "private student text" not in encoded
