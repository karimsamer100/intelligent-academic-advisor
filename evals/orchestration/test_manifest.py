"""Offline tests for the B5 reproducibility manifest."""

from __future__ import annotations

import json
from types import SimpleNamespace

from app.planning.domain.version import DatasetVersion

from manifest import (
    build_run_manifest,
    case_set_sha256,
    collect_provider_metadata,
    collect_repository_metadata,
    dataset_identity_from_adapter,
    text_sha256,
)


def test_case_hash_is_stable_for_mapping_order_but_sensitive_to_case_order() -> None:
    first = [
        {"id": "first", "config": {"a": 1, "b": 2}},
        {"id": "second", "prompt": "Ask about CSE221"},
    ]
    same_content_different_mapping_order = [
        {"config": {"b": 2, "a": 1}, "id": "first"},
        {"prompt": "Ask about CSE221", "id": "second"},
    ]

    assert case_set_sha256(first) == case_set_sha256(
        same_content_different_mapping_order
    )
    assert case_set_sha256(first) != case_set_sha256(list(reversed(first)))


def test_prompt_hash_changes_when_exact_prompt_changes() -> None:
    assert text_sha256("advisor-system-v7") != text_sha256("advisor-system-v8")


def test_dataset_identity_uses_loaded_b4_revision_without_promoting_authority() -> None:
    adapter = SimpleNamespace(
        source_mode="NORMALIZED_DEVELOPMENT",
        dataset_version=DatasetVersion(
            version="academic-data-normalized-development",
            source="normalized",
            revision="a" * 64,
        ),
    )
    identity = dataset_identity_from_adapter(adapter)

    assert identity["version"] == "academic-data-normalized-development"
    assert identity["source_mode"] == "NORMALIZED_DEVELOPMENT"
    assert identity["revision"] == "a" * 64
    assert identity["non_authoritative"] is True
    assert "source_hash" not in identity

    changed = dataset_identity_from_adapter(
        SimpleNamespace(
            source_mode="NORMALIZED_DEVELOPMENT",
            dataset_version=DatasetVersion(
                version="academic-data-normalized-development",
                source="normalized",
                revision="b" * 64,
            ),
        )
    )
    assert changed["revision"] != identity["revision"]


def test_missing_provider_metadata_is_explicit_and_does_not_leak_error_text() -> None:
    metadata = collect_provider_metadata(object())

    assert metadata["digest"] is None
    assert metadata["runtime_version"] is None
    assert metadata["unavailable"]
    assert "object" not in json.dumps(metadata)


def test_missing_digest_is_distinguished_from_missing_provider_metadata() -> None:
    class Provider:
        def get_model_metadata(self) -> dict[str, object]:
            return {
                "model_name": "qwen-test",
                "digest": None,
                "runtime_version": "0.12.0",
                "unavailable": [],
            }

    metadata = collect_provider_metadata(Provider())

    assert metadata["model_name"] == "qwen-test"
    assert metadata["digest"] is None
    assert "model_digest_unavailable" in metadata["unavailable"]


def test_repository_manifest_distinguishes_clean_and_dirty_states(monkeypatch) -> None:
    import manifest

    responses = {
        ("rev-parse", "HEAD"): ("a" * 40, None),
        ("status", "--porcelain", "--untracked-files=normal"): ("", None),
    }
    monkeypatch.setattr(
        manifest,
        "_run_git",
        lambda _root, *arguments: responses[arguments],
    )
    clean = collect_repository_metadata(SimpleNamespace())
    assert clean.commit_sha.value == "a" * 40
    assert clean.working_tree_dirty.value is False

    responses[("status", "--porcelain", "--untracked-files=normal")] = (
        " M evals/orchestration/live_eval.py",
        None,
    )
    dirty = collect_repository_metadata(SimpleNamespace())
    assert dirty.working_tree_dirty.value is True


def test_manifest_is_typed_and_privacy_safe() -> None:
    manifest = build_run_manifest(
        repo_root=None,
        selected_cases=[{"id": "eligibility_en", "prompt": "Student SECRET"}],
        case_schema_version="orchestration-eval-v3",
        repetitions=3,
        started_at="2026-10-18T00:00:00+00:00",
        ended_at="2026-10-18T00:00:01+00:00",
        prompt_version="advisor-system-v7",
        prompt_hashes=["b" * 64],
        configured_model="qwen-test",
        actual_response_models=["qwen-test"],
        provider_metadata={
            "model_name": "qwen-test",
            "digest": "sha256:test",
            "runtime_version": "0.12.0",
        },
        dataset_identity={
            "version": "academic-data-normalized-development",
            "source_mode": "NORMALIZED_DEVELOPMENT",
            "source": "normalized",
            "revision": "c" * 64,
            "non_authoritative": True,
        },
    )

    payload = manifest.to_dict()
    encoded = json.dumps(payload, ensure_ascii=False)

    assert payload["schema_version"] == "orchestration-run-manifest-v1"
    assert payload["cases"]["repetitions_per_case"] == 3
    assert payload["model"]["ollama_digest"]["value"] == "sha256:test"
    assert payload["model"]["turn_timeout_seconds"]["available"] is False
    assert (
        payload["model"]["turn_timeout_seconds"]["unavailable_reason"]
        == "not_configured"
    )
    assert payload["academic_data"]["revision"] == "c" * 64
    assert "SECRET" not in encoded
    assert "student" not in encoded.casefold()
    assert "host" not in payload["environment"]
