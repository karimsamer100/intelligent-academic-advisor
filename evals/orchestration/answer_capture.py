"""Opt-in, privacy-safe capture of the raw (pre-guard) model answer for evaluation diagnosis.

The student-visible answer is rendered deterministically from trusted tool results; the model's
own prose is only an optional explanation and is inspected by the grounding guard.  When a guard
reports ``SAFE_FALLBACK`` the persisted report previously held only issue codes, so the offending
prose could not be examined.  This module produces a bounded, redacted copy of that prose.

Default is OFF (``--capture-model-answer`` enables it).  The capture never stores:

* inline reasoning (``<think>``/``<thinking>``/``<reasoning>``/``<thought>`` blocks, closed or not);
* the trusted student identifier, GPA values or earned/total credit figures (redacted);
* more than ``MAX_CAPTURE_CHARS`` characters (truncated with an explicit marker).

Separate provider "thinking" metadata is never read: only ``GenerationResponse.content`` is used.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any

MAX_CAPTURE_CHARS = 2_000
TRUNCATION_MARKER = " …[truncated]"
_REASONING_TAGS = ("think", "thinking", "reasoning", "thought")
_CLOSED_BLOCK = re.compile(
    r"<\s*(?P<tag>" + "|".join(_REASONING_TAGS) + r")\b[^>]*>.*?<\s*/\s*(?P=tag)\s*>",
    re.IGNORECASE | re.DOTALL,
)
_OPEN_BLOCK = re.compile(
    r"<\s*(?:" + "|".join(_REASONING_TAGS) + r")\b[^>]*>.*\Z",
    re.IGNORECASE | re.DOTALL,
)
_STRAY_CLOSE = re.compile(
    r"<\s*/\s*(?:" + "|".join(_REASONING_TAGS) + r")\s*>", re.IGNORECASE
)


def strip_inline_reasoning(text: str) -> tuple[str, bool]:
    """Remove inline reasoning blocks; return ``(clean_text, anything_removed)``."""

    cleaned = _CLOSED_BLOCK.sub("", text)
    cleaned = _OPEN_BLOCK.sub("", cleaned)  # an unterminated block hides the rest
    cleaned = _STRAY_CLOSE.sub("", cleaned)
    return cleaned.strip(), cleaned.strip() != text.strip()


def capture_model_answer(
    raw: str | None,
    *,
    redact: Callable[[str], str],
    max_chars: int = MAX_CAPTURE_CHARS,
) -> dict[str, Any]:
    """Return the bounded, redacted capture payload for one raw model answer."""

    if raw is None or not raw.strip():
        return {"available": False}
    visible, stripped = strip_inline_reasoning(raw)
    redacted = redact(visible)
    truncated = len(redacted) > max_chars
    if truncated:
        redacted = redacted[:max_chars].rstrip() + TRUNCATION_MARKER
    return {
        "available": True,
        "text": redacted,
        "chars_before_truncation": len(visible),
        "truncated": truncated,
        "inline_reasoning_stripped": stripped,
        # Lets two reports be correlated without comparing text.
        "sha256_of_visible_text": hashlib.sha256(visible.encode("utf-8")).hexdigest(),
    }


def final_generation_text(calls: Sequence[Any]) -> str | None:
    """Content of the last provider response, only when it ended the turn without tool calls."""

    for call in reversed(calls):
        response = getattr(call, "response", None)
        if response is None:
            continue
        if getattr(response, "tool_calls", None):
            return None
        return getattr(response, "content", None)
    return None


def answer_capture_payload(
    *,
    enabled: bool,
    calls: Sequence[Any],
    grounding: Mapping[str, Any] | None,
    final_answer: str | None,
    redact: Callable[[str], str],
) -> dict[str, Any]:
    """Report field ``answer_capture``.  Disabled captures carry no text at all."""

    if not enabled:
        return {"enabled": False}
    grounding = grounding or {}
    status = grounding.get("status")
    return {
        "enabled": True,
        "pre_guard_answer": capture_model_answer(final_generation_text(calls), redact=redact),
        "post_guard_answer": final_answer,
        "grounding_status": status,
        "grounding_issues": list(grounding.get("issues", [])),
        "fallback_applied": status == "SAFE_FALLBACK",
    }
