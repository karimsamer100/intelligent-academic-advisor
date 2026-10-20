"""Typed, privacy-safe metadata for reproducible orchestration evaluations.

The manifest identifies inputs and execution conditions without persisting
student payloads, prompts, provider errors, or machine-specific addresses.
It is evaluation metadata only; it does not change application generation.
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence


MANIFEST_SCHEMA_VERSION = "orchestration-run-manifest-v1"
RUNNER_SCHEMA_VERSION = "orchestration-live-eval-v3"


@dataclass(frozen=True, slots=True)
class AvailableMetadata:
    """A value which is either available or explicitly unavailable."""

    value: Any = None
    unavailable_reason: str | None = None

    @property
    def available(self) -> bool:
        return self.unavailable_reason is None and self.value is not None

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "value": self.value,
            "unavailable_reason": self.unavailable_reason,
        }


@dataclass(frozen=True, slots=True)
class RepositoryMetadata:
    commit_sha: AvailableMetadata
    working_tree_dirty: AvailableMetadata
    unavailable: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "commit_sha": self.commit_sha.to_dict(),
            "working_tree_dirty": self.working_tree_dirty.to_dict(),
            "metadata_unavailable": list(self.unavailable),
        }


@dataclass(frozen=True, slots=True)
class ModelMetadata:
    configured_model: AvailableMetadata
    actual_response_models: tuple[str, ...]
    ollama_model_name: AvailableMetadata
    ollama_digest: AvailableMetadata
    ollama_runtime_version: AvailableMetadata
    num_ctx: AvailableMetadata
    sampling: Mapping[str, AvailableMetadata]
    thinking_policy: AvailableMetadata
    generation_caps: Mapping[str, AvailableMetadata]
    turn_timeout_seconds: AvailableMetadata = AvailableMetadata(
        value=None,
        unavailable_reason="not_configured",
    )
    context_budget: Mapping[str, AvailableMetadata] = field(default_factory=dict)
    unavailable: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "configured_model": self.configured_model.to_dict(),
            "actual_response_models": list(self.actual_response_models),
            "ollama_model_name": self.ollama_model_name.to_dict(),
            "ollama_digest": self.ollama_digest.to_dict(),
            "ollama_runtime_version": self.ollama_runtime_version.to_dict(),
            "num_ctx": self.num_ctx.to_dict(),
            "sampling": {
                name: value.to_dict() for name, value in self.sampling.items()
            },
            "thinking_policy": self.thinking_policy.to_dict(),
            "generation_caps": {
                name: value.to_dict() for name, value in self.generation_caps.items()
            },
            "turn_timeout_seconds": self.turn_timeout_seconds.to_dict(),
            "context_budget": {
                name: value.to_dict() for name, value in self.context_budget.items()
            },
            "metadata_unavailable": list(self.unavailable),
        }


@dataclass(frozen=True, slots=True)
class EvaluationRunManifest:
    """Serializable manifest attached to one live-evaluation report."""

    repository: RepositoryMetadata
    model: ModelMetadata
    academic_data: Mapping[str, Any]
    prompt: Mapping[str, Any]
    cases: Mapping[str, Any]
    environment: Mapping[str, Any]
    started_at: str
    ended_at: str | None
    unavailable_dependencies: tuple[str, ...] = ()
    usage_metrics: Mapping[str, Any] = field(default_factory=dict)
    schema_version: str = MANIFEST_SCHEMA_VERSION
    runner_schema_version: str = RUNNER_SCHEMA_VERSION

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "runner_schema_version": self.runner_schema_version,
            "repository": self.repository.to_dict(),
            "model": self.model.to_dict(),
            "academic_data": dict(self.academic_data),
            "prompt": dict(self.prompt),
            "cases": dict(self.cases),
            "environment": dict(self.environment),
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "unavailable_dependencies": list(self.unavailable_dependencies),
            "usage_metrics": dict(self.usage_metrics),
        }


def _unavailable(reason: str) -> AvailableMetadata:
    return AvailableMetadata(value=None, unavailable_reason=reason)


def _available(value: Any) -> AvailableMetadata:
    return AvailableMetadata(value=value)


def _canonical_json(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def text_sha256(value: str) -> str:
    """Hash exact UTF-8 text without timestamps or machine paths."""

    if not isinstance(value, str):
        raise TypeError("value must be a string")
    return _sha256_bytes(value.encode("utf-8"))


def case_set_sha256(cases: Sequence[Mapping[str, Any]]) -> str:
    """Hash selected case configurations in order with canonical JSON."""

    return _sha256_bytes(_canonical_json([dict(case) for case in cases]))


def _run_git(repo_root: Path, *arguments: str) -> tuple[str | None, str | None]:
    try:
        completed = subprocess.run(
            ["git", *arguments],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None, "git_metadata_unavailable"
    if completed.returncode != 0:
        return None, "git_metadata_unavailable"
    return completed.stdout.strip(), None


def collect_repository_metadata(repo_root: Path | None) -> RepositoryMetadata:
    """Collect only SHA/dirty state; never persist repository paths or diffs."""

    if repo_root is None:
        reason = "repository_root_unavailable"
        return RepositoryMetadata(
            commit_sha=_unavailable(reason),
            working_tree_dirty=_unavailable(reason),
            unavailable=(reason,),
        )

    commit_sha, commit_error = _run_git(repo_root, "rev-parse", "HEAD")
    status, status_error = _run_git(
        repo_root,
        "status",
        "--porcelain",
        "--untracked-files=normal",
    )
    unavailable = tuple(
        dict.fromkeys(
            error for error in (commit_error, status_error) if error is not None
        )
    )
    return RepositoryMetadata(
        commit_sha=(
            _available(commit_sha)
            if commit_sha
            else _unavailable(commit_error or "commit_sha_unavailable")
        ),
        working_tree_dirty=(
            _available(bool(status))
            if status is not None
            else _unavailable(status_error or "working_tree_state_unavailable")
        ),
        unavailable=unavailable,
    )


def collect_environment_metadata() -> dict[str, Any]:
    """Return a sanitized runtime summary without host/network identifiers."""

    return {
        "platform": platform.system() or "unavailable",
        "platform_release": platform.release() or "unavailable",
        "python_implementation": platform.python_implementation() or "unavailable",
        "python_version": platform.python_version() or "unavailable",
    }


def collect_provider_metadata(provider: Any) -> dict[str, Any]:
    """Call an optional provider metadata hook once and bound its output."""

    discover = getattr(provider, "get_model_metadata", None)
    if not callable(discover):
        return {
            "model_name": None,
            "digest": None,
            "runtime_version": None,
            "unavailable": ["provider_metadata_endpoint_not_supported"],
        }
    try:
        raw = discover()
    except Exception:  # noqa: BLE001 - metadata must not block evaluation
        return {
            "model_name": None,
            "digest": None,
            "runtime_version": None,
            "unavailable": ["provider_metadata_request_failed"],
        }
    if not isinstance(raw, Mapping):
        return {
            "model_name": None,
            "digest": None,
            "runtime_version": None,
            "unavailable": ["provider_metadata_invalid"],
        }

    unavailable = [
        str(item)
        for item in raw.get("unavailable", [])
        if isinstance(item, str) and item
    ]
    values: dict[str, Any] = {}
    for key, missing_reason in (
        ("model_name", "model_name_unavailable"),
        ("digest", "model_digest_unavailable"),
        ("runtime_version", "runtime_version_unavailable"),
    ):
        value = raw.get(key)
        if isinstance(value, str) and value.strip():
            values[key] = value.strip()
        else:
            values[key] = None
            unavailable.append(missing_reason)
    values["unavailable"] = list(dict.fromkeys(unavailable))
    return values


def dataset_identity_from_adapter(adapter: Any) -> dict[str, Any]:
    """Project loaded B4 identity without reinterpreting manifest ``source_hash``."""

    source_mode_value = getattr(adapter, "source_mode", None)
    source_mode = getattr(source_mode_value, "value", source_mode_value)
    source_mode = str(source_mode) if source_mode is not None else None
    version = getattr(adapter, "dataset_version", None)
    version_value = getattr(version, "version", None)
    source = getattr(version, "source", None)
    revision = getattr(version, "revision", None)
    non_authoritative = (
        source_mode != "VERIFIED_AUTHORITATIVE" if source_mode is not None else None
    )
    limitations: list[str] = []
    if non_authoritative is True:
        limitations.append("normalized_or_non_authoritative_data")
    if revision is None:
        limitations.append("content_revision_unavailable")
    return {
        "version": version_value,
        "source_mode": source_mode,
        "source": source,
        "revision": revision,
        "non_authoritative": non_authoritative,
        "identity_limitations": limitations,
    }


def _metadata_map(
    values: Mapping[str, Any] | None,
    *,
    default_reason: str,
) -> dict[str, AvailableMetadata]:
    return {
        key: (_available(value) if value is not None else _unavailable(default_reason))
        for key, value in (values or {}).items()
    }


def build_run_manifest(
    *,
    repo_root: Path | None,
    selected_cases: Sequence[Mapping[str, Any]],
    case_schema_version: str | None,
    repetitions: int,
    started_at: str,
    ended_at: str | None,
    prompt_version: str | None,
    prompt_hashes: Sequence[str],
    configured_model: str | None,
    actual_response_models: Sequence[str],
    provider_metadata: Mapping[str, Any] | None,
    dataset_identity: Mapping[str, Any] | None,
    num_ctx: int | None = None,
    sampling: Mapping[str, Any] | None = None,
    thinking_policy: str | None = None,
    generation_caps: Mapping[str, Any] | None = None,
    turn_timeout_seconds: float | None = None,
    context_budget: Mapping[str, Any] | None = None,
    usage_metrics: Mapping[str, Any] | None = None,
    unavailable_dependencies: Sequence[str] = (),
    case_set_loaded: bool = True,
    selection_mode: str = "selected_cases",
) -> EvaluationRunManifest:
    """Build the additive manifest from already selected, bounded inputs."""

    if repetitions < 1:
        raise ValueError("repetitions must be positive")
    provider = provider_metadata or {}
    provider_unavailable = [
        str(item)
        for item in provider.get("unavailable", [])
        if isinstance(item, str) and item
    ]
    observed_models = tuple(
        dict.fromkeys(
            str(model)
            for model in actual_response_models
            if isinstance(model, str) and model.strip()
        )
    )
    unique_prompt_hashes = tuple(
        dict.fromkeys(
            prompt_hash
            for prompt_hash in prompt_hashes
            if isinstance(prompt_hash, str) and prompt_hash
        )
    )
    prompt_metadata = (
        _available(unique_prompt_hashes[0])
        if len(unique_prompt_hashes) == 1
        else _unavailable(
            "prompt_not_observed"
            if not unique_prompt_hashes
            else "multiple_prompt_hashes_observed"
        )
    )
    prompt_payload = {
        "advisor_prompt_version": prompt_version,
        "advisor_prompt_version_available": prompt_version is not None,
        "advisor_prompt_version_unavailable_reason": (
            None if prompt_version is not None else "prompt_version_unavailable"
        ),
        "advisor_prompt_sha256": prompt_metadata.to_dict(),
        "prompt_hash_scope": "exact_observed_system_message",
    }
    case_payload = {
        "case_schema_version": case_schema_version,
        "case_schema_version_available": case_schema_version is not None,
        "case_schema_version_unavailable_reason": (
            None
            if case_schema_version is not None
            else "case_schema_version_unavailable"
        ),
        "case_set_sha256": (
            case_set_sha256(selected_cases) if case_set_loaded else None
        ),
        "case_set_available": case_set_loaded,
        "case_set_unavailable_reason": (
            None if case_set_loaded else "evaluation_cases_not_loaded"
        ),
        "case_set_scope": "selected_case_configurations_in_order",
        "selected_case_ids": [str(case.get("id")) for case in selected_cases],
        "repetitions_per_case": repetitions,
        "selection_mode": selection_mode,
    }
    model_unavailable = list(provider_unavailable)
    if configured_model is None:
        model_unavailable.append("configured_model_unavailable")
    if not observed_models:
        model_unavailable.append("actual_response_model_unavailable")
    model = ModelMetadata(
        configured_model=(
            _available(configured_model)
            if configured_model is not None
            else _unavailable("configured_model_unavailable")
        ),
        actual_response_models=observed_models,
        ollama_model_name=(
            _available(provider.get("model_name"))
            if provider.get("model_name")
            else _unavailable("model_name_unavailable")
        ),
        ollama_digest=(
            _available(provider.get("digest"))
            if provider.get("digest")
            else _unavailable("model_digest_unavailable")
        ),
        ollama_runtime_version=(
            _available(provider.get("runtime_version"))
            if provider.get("runtime_version")
            else _unavailable("runtime_version_unavailable")
        ),
        num_ctx=(
            _available(num_ctx)
            if num_ctx is not None
            else _unavailable("not_configured")
        ),
        sampling=_metadata_map(sampling, default_reason="not_configured"),
        thinking_policy=(
            _available(thinking_policy)
            if thinking_policy is not None
            else _unavailable("unspecified")
        ),
        generation_caps=_metadata_map(
            generation_caps,
            default_reason="not_configured",
        ),
        turn_timeout_seconds=(
            _available(turn_timeout_seconds)
            if turn_timeout_seconds is not None
            else _unavailable("not_configured")
        ),
        context_budget=_metadata_map(
            context_budget,
            default_reason="not_configured",
        ),
        unavailable=tuple(dict.fromkeys(model_unavailable)),
    )
    academic = dict(dataset_identity or {})
    if not academic:
        academic = {
            "version": None,
            "source_mode": None,
            "source": None,
            "revision": None,
            "non_authoritative": None,
            "identity_limitations": ["dataset_identity_unavailable"],
        }
    return EvaluationRunManifest(
        repository=collect_repository_metadata(repo_root),
        model=model,
        academic_data=academic,
        prompt=prompt_payload,
        cases=case_payload,
        environment=collect_environment_metadata(),
        started_at=started_at,
        ended_at=ended_at,
        unavailable_dependencies=tuple(dict.fromkeys(unavailable_dependencies)),
        usage_metrics=dict(usage_metrics or {}),
    )


__all__ = [
    "AvailableMetadata",
    "EvaluationRunManifest",
    "MANIFEST_SCHEMA_VERSION",
    "RUNNER_SCHEMA_VERSION",
    "build_run_manifest",
    "case_set_sha256",
    "collect_environment_metadata",
    "collect_provider_metadata",
    "collect_repository_metadata",
    "dataset_identity_from_adapter",
    "text_sha256",
]
