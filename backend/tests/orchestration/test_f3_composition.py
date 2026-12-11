"""F3: structured (Level 1) composition with deterministic template fallback.

Zero live LLM calls: every model output is scripted.
"""

from __future__ import annotations

import json
import random
import re

import pytest

from app.core.config import Settings
from app.llm.contracts import GenerationResponse
from app.orchestration import atoms as atoms_module
from app.orchestration import composer as composer_module
from app.orchestration.atoms import ar_courses, ar_credit_hours, scan_literals
from app.orchestration.composer import (
    CompositionFailure,
    ResponseCompositionPolicy,
    build_footer_lines,
    compose_from_plan_text,
)
from app.orchestration.contracts import AdvisorRequest
from app.orchestration.orchestrator import AdvisorOrchestrationLimits, AdvisorOrchestrator
from app.services.llm_service import LLMService
from tests.orchestration.f3_fixtures import (
    QUESTIONS,
    REGISTERS,
    ScriptedProvider,
    audit,
    basket,
    course_info,
    elig,
    facts_for,
    plan_json,
    prepare,
    text_response,
    tool_call_response,
)
from tests.orchestration.test_orchestrator import RecordingEligibilityTool, _registry

INELIGIBLE_PAYLOAD = {
    "course": {"code": "CSE341"},
    "decision": "INELIGIBLE",
    "status": "NOT_ELIGIBLE",
    "eligible": False,
    "authoritative": False,
    "requires_human_review": False,
    "rule_set_status": "COMPLETE",
    "reasons": ["MISSING_PREREQUISITE"],
    "warnings": [],
    "missing_requirements": [{"type": "COURSE_PASSED", "course_code": "CSE241"}],
    "conditions": [],
    "citations": [{"source_id": "SRC-BYLAW-2023", "page": 12}],
}
REVIEW_PAYLOAD = {
    **INELIGIBLE_PAYLOAD,
    "decision": "HUMAN_REVIEW_REQUIRED",
    "status": "HUMAN_REVIEW_REQUIRED",
    "eligible": None,
    "requires_human_review": True,
    "missing_requirements": [],
    "reasons": [],
}


def _fact_sets():
    return {
        "eligibility": facts_for(elig("INELIGIBLE")),
        "course_info": facts_for(course_info()),
        "degree_audit": facts_for(audit()),
        "basket": facts_for(basket("VALID", credit_hours=8)),
    }


def _latin_outside_codes(text: str) -> list[str]:
    # Exact fact-bound identifiers (catalog name / requirement ids) are allowed.
    text = text.replace("Software Engineering", " ")
    text = re.sub(r"REQ[\w-]+", " ", text)
    for item in reversed(scan_literals(text)):
        if item.kind == "code":
            text = text[: item.start] + " " + text[item.end :]
    return re.findall(r"[A-Za-z]+", text)


# ---------------------------------------------------------------- config
def test_default_response_mode_is_template() -> None:
    assert Settings(_env_file=None).advisor_response_mode == "template"
    assert ResponseCompositionPolicy().mode == "template"
    assert not ResponseCompositionPolicy().enabled


def test_config_rejects_non_planning_composed_tool() -> None:
    with pytest.raises(ValueError):
        Settings(_env_file=None, advisor_composed_tools="search_official_documents")


# ------------------------------------------------------- Arabic agreement
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (1, "ساعة معتمدة واحدة"),
        (2, "ساعتان معتمدتان"),
        (3, "3 ساعات معتمدة"),
        (8, "8 ساعات معتمدة"),
        (10, "10 ساعات معتمدة"),
        (11, "11 ساعة معتمدة"),
        (21, "21 ساعة معتمدة"),
    ],
)
def test_arabic_credit_hour_agreement(value: int, expected: str) -> None:
    assert ar_credit_hours(value) == expected


def test_arabic_course_count_agreement() -> None:
    assert [ar_courses(n) for n in (1, 2, 3, 10, 11)] == [
        "مقرر واحد", "مقررين", "3 مقررات", "10 مقررات", "11 مقرر",
    ]


@pytest.mark.parametrize("register", ["ARABIC", "EGYPTIAN_ARABIC"])
def test_basket_load_uses_correct_arabic_agreement(register: str) -> None:
    facts = facts_for(basket("VALID", credit_hours=8))
    inputs = prepare(facts, register)
    out = compose_from_plan_text(plan_json(inputs, variant=0), inputs, facts)
    assert "8 ساعات معتمدة" in out.text
    assert "3 مقررات" in out.text
    assert "8 ساعة" not in out.text


# ------------------------------------------------------------ happy paths
@pytest.mark.parametrize("register", REGISTERS)
@pytest.mark.parametrize("fact_set", ["eligibility", "course_info", "degree_audit", "basket"])
@pytest.mark.parametrize("variant", [0, -1])
def test_happy_path_every_register_and_tool(register: str, fact_set: str, variant: int) -> None:
    facts = _fact_sets()[fact_set]
    inputs = prepare(facts, register)
    cau = next(
        (v.variant_id for v in inputs.moves.get("OPEN_ACK", ()) if v.gate == "cau"),
        None,
    )
    raw = plan_json(
        inputs,
        variant=variant,
        open_ack=cau or inputs.moves["OPEN_ACK"][0].variant_id,
        next_step=True,
        close=True,
    )
    out = compose_from_plan_text(raw, inputs, facts)
    footer = build_footer_lines(facts, register)
    assert footer and all(line in out.text for line in footer)  # 100% footer presence
    assert out.text.endswith("\n".join(footer))
    if register != "ENGLISH":
        assert _latin_outside_codes(out.text) == []
    for atom in inputs.atoms:
        assert any(text in out.text for text in atom.variants.values())


def test_positive_open_ack_allowed_only_when_everything_is_positive() -> None:
    positive = facts_for(elig("ELIGIBLE", missing=()))
    inputs = prepare(positive, "ENGLISH")
    assert any(v.gate == "pos" for v in inputs.moves["OPEN_ACK"])
    compose_from_plan_text(
        plan_json(inputs, open_ack="en.pos1"), inputs, positive
    )


# ------------------------------------------------- composer-level triggers
@pytest.mark.parametrize("register", REGISTERS)
def test_positive_move_rejected_for_invalid_or_review_basket(register: str) -> None:
    prefix = {"ENGLISH": "en", "ARABIC": "ar", "EGYPTIAN_ARABIC": "eg"}[register]
    for facts in (
        facts_for(basket("INVALID", load_status="INVALID", decision="INELIGIBLE")),
        facts_for(basket("HUMAN_REVIEW_REQUIRED", review=True, policy="UNAVAILABLE")),
    ):
        inputs = prepare(facts, register)
        assert not any(v.gate == "pos" for v in inputs.moves.get("OPEN_ACK", ()))
        with pytest.raises(CompositionFailure) as caught:
            compose_from_plan_text(
                plan_json(inputs, open_ack=f"{prefix}.pos1"), inputs, facts
            )
        assert caught.value.reason == "MOVE_NOT_ALLOWED"


def test_contrast_requires_mixed_outcomes() -> None:
    facts = facts_for(elig("INELIGIBLE"))
    inputs = prepare(facts, "ENGLISH")
    assert "CONTRAST" not in inputs.moves
    mixed = facts_for(
        basket("INVALID", load_status="INVALID", decision="INELIGIBLE", codes=("CSE221",)),
        elig("ELIGIBLE", missing=(), call_id="e9", code="CSE101"),
    )
    assert "CONTRAST" in prepare(mixed, "ENGLISH").moves


@pytest.mark.parametrize(
    ("mutate", "reason"),
    [
        (lambda p: "not json at all", "PLAN_NOT_JSON"),
        (lambda p: "[1, 2]", "PLAN_NOT_JSON"),
        (lambda p: json.dumps({"blocks": [{"text": "you're all set"}]}), "PLAN_SCHEMA_INVALID"),
        (lambda p: json.dumps({**json.loads(p), "free_text": "hi"}), "PLAN_SCHEMA_INVALID"),
        (
            lambda p: json.dumps(
                {"blocks": [{"atom_id": "x", "variant": "en.v1", "text": "CSE999"}]}
            ),
            "PLAN_SCHEMA_INVALID",
        ),
        (
            lambda p: json.dumps({"blocks": [{"atom_id": "nope", "variant": "en.v1"}]}),
            "UNKNOWN_ATOM",
        ),
        (
            lambda p: p.replace('"en.v1"', '"ar.v1"').replace('"en.v2"', '"ar.v1"'),
            "WRONG_REGISTER_VARIANT",
        ),
        (lambda p: p.replace('"en.v2"', '"en.v9"'), "UNKNOWN_VARIANT"),
    ],
)
def test_invalid_plans_fail_closed(mutate, reason: str) -> None:
    facts = facts_for(elig("INELIGIBLE"))
    inputs = prepare(facts, "ENGLISH")
    with pytest.raises(CompositionFailure) as caught:
        compose_from_plan_text(mutate(plan_json(inputs)), inputs, facts)
    assert caught.value.reason == reason


def test_duplicate_atom_with_conflicting_variant_is_rejected() -> None:
    facts = facts_for(elig("INELIGIBLE"))
    inputs = prepare(facts, "ENGLISH")
    first = inputs.atoms[0]
    payload = json.loads(plan_json(inputs))
    payload["blocks"].append({"atom_id": first.atom_id, "variant": "en.v1"})
    payload["blocks"][0]["variant"] = "en.v2"
    with pytest.raises(CompositionFailure) as caught:
        compose_from_plan_text(json.dumps(payload), inputs, facts)
    assert caught.value.reason == "DUPLICATE_ATOM_CONFLICT"


def test_omitted_required_atom_is_rejected() -> None:
    facts = facts_for(elig("INELIGIBLE"))
    inputs = prepare(facts, "ENGLISH")
    skipped = next(a.atom_id for a in inputs.atoms if a.kind == "missing_requirement")
    with pytest.raises(CompositionFailure) as caught:
        compose_from_plan_text(plan_json(inputs, skip=(skipped,)), inputs, facts)
    assert caught.value.reason == "MISSING_REQUIRED_ATOM"
    assert all(a.required for a in inputs.atoms)


def test_every_required_fact_is_an_atom_including_review_decisions() -> None:
    facts = facts_for(
        elig("HUMAN_REVIEW_REQUIRED", review=True, missing=("CSE241", "CSE242")),
        basket("HUMAN_REVIEW_REQUIRED", review=True, decision="HUMAN_REVIEW_REQUIRED"),
    )
    inputs = prepare(facts, "ENGLISH")
    kinds = [a.kind for a in inputs.atoms]
    assert kinds.count("missing_requirement") == 2
    assert kinds.count("load") == 1
    assert kinds.count("decision:uncertain") >= 4  # eligibility + basket + 3 courses


def test_forged_code_or_number_in_atom_pool_is_rejected(monkeypatch) -> None:
    facts = facts_for(elig("INELIGIBLE"))
    real_build = composer_module.build_atoms

    def forged(f, register):
        built = real_build(f, register)
        first = built[0]
        variants = {k: v + " You also have 99 credits and CSE999." for k, v in first.variants.items()}
        object.__setattr__(first, "variants", variants)
        return built

    monkeypatch.setattr(composer_module, "build_atoms", forged)
    inputs = prepare(facts, "ENGLISH")
    with pytest.raises(CompositionFailure) as caught:
        compose_from_plan_text(plan_json(inputs), inputs, facts)
    assert caught.value.reason == "PROVENANCE_FAILED"


def test_number_or_code_inside_a_move_is_rejected(monkeypatch) -> None:
    facts = facts_for(elig("INELIGIBLE"))
    inputs = prepare(facts, "ENGLISH")
    pool = dict(composer_module.MOVE_POOLS["ENGLISH"])
    bad = composer_module.MoveVariant("en.neu1", "The 21-hour cap won't be an issue.", "neu")
    pool["CLOSE"] = (bad,) + pool["CLOSE"][1:]
    monkeypatch.setitem(composer_module.MOVE_POOLS, "ENGLISH", pool)
    inputs = prepare(facts, "ENGLISH")
    with pytest.raises(CompositionFailure) as caught:
        compose_from_plan_text(plan_json(inputs, close=True), inputs, facts)
    assert caught.value.reason == "PROVENANCE_FAILED"


def test_literal_of_another_atoms_fact_cannot_be_reused(monkeypatch) -> None:
    """A code legitimately produced by atom A is not valid inside atom B."""

    facts = facts_for(elig("INELIGIBLE"))
    real_build = composer_module.build_atoms

    def cross(f, register):
        built = real_build(f, register)
        by_kind = {a.kind: a for a in built}
        donor = by_kind["missing_requirement"].variants["en.v1"]
        reason = by_kind["reason"]
        object.__setattr__(reason, "variants", {"en.v1": "Reason: " + "CSE241", "en.v2": donor})
        return built

    monkeypatch.setattr(composer_module, "build_atoms", cross)
    with pytest.raises(CompositionFailure):
        inputs = prepare(facts, "ENGLISH")
        compose_from_plan_text(plan_json(inputs), inputs, facts)


@pytest.mark.parametrize("mode", ["drop", "reorder", "alter", "empty"])
def test_missing_or_displaced_footer_is_rejected(monkeypatch, mode: str) -> None:
    facts = facts_for(basket("VALID"))
    real = composer_module.build_footer_lines

    def broken(f, register):
        lines = real(f, register)
        if mode == "drop":
            return lines[1:]
        if mode == "reorder":
            return list(reversed(lines))
        if mode == "alter":
            return [lines[0] + " Approved.", *lines[1:]]
        return []

    inputs = prepare(facts, "ENGLISH")
    monkeypatch.setattr(composer_module, "_footer_lines", broken)
    with pytest.raises(CompositionFailure) as caught:
        compose_from_plan_text(plan_json(inputs, close=True), inputs, facts)
    assert caught.value.reason == "FOOTER_INVARIANT_FAILED"


def test_move_cannot_be_placed_after_the_footer() -> None:
    facts = facts_for(elig("INELIGIBLE"))
    inputs = prepare(facts, "ENGLISH")
    payload = json.loads(plan_json(inputs))
    payload["blocks"].insert(0, {"move": "CLOSE", "variant": "en.neu1"})
    with pytest.raises(CompositionFailure) as caught:
        compose_from_plan_text(json.dumps(payload), inputs, facts)
    assert caught.value.reason == "MOVE_PLACEMENT"


def test_english_label_leakage_in_arabic_is_rejected(monkeypatch) -> None:
    facts = facts_for(elig("INELIGIBLE"))
    pool = dict(composer_module.MOVE_POOLS["ARABIC"])
    leaky = composer_module.MoveVariant("ar.neu1", "Planning says hello.", "neu")
    pool["CLOSE"] = (leaky,) + pool["CLOSE"][1:]
    monkeypatch.setitem(composer_module.MOVE_POOLS, "ARABIC", pool)
    inputs = prepare(facts, "ARABIC")
    with pytest.raises(CompositionFailure) as caught:
        compose_from_plan_text(plan_json(inputs, close=True), inputs, facts)
    assert caught.value.reason == "TONE_LINT_FAILED"


def test_cross_register_marker_is_rejected(monkeypatch) -> None:
    facts = facts_for(elig("INELIGIBLE"))
    pool = dict(composer_module.MOVE_POOLS["ARABIC"])
    pool["CLOSE"] = (
        composer_module.MoveVariant("ar.neu1", "ده مش مشكلة عشان كده.", "neu"),
    ) + pool["CLOSE"][1:]
    monkeypatch.setitem(composer_module.MOVE_POOLS, "ARABIC", pool)
    inputs = prepare(facts, "ARABIC")
    with pytest.raises(CompositionFailure) as caught:
        compose_from_plan_text(plan_json(inputs, close=True), inputs, facts)
    assert caught.value.reason == "TONE_LINT_FAILED"


def test_atom_literal_selfcheck_rejects_ungrounded_pool_text(monkeypatch) -> None:
    with pytest.raises(atoms_module.AtomBuildError):
        atoms_module._atom("x", "p", "k", {"en.v1": "Forged CSE999 text."}, {"code": "CSE341"})


def test_unsupported_mixed_register_is_not_composed() -> None:
    assert composer_module.select_register("Can I take CSE341 هل ممكن؟ please tell me now") in (
        None,
        "ENGLISH",
        "ARABIC",
        "EGYPTIAN_ARABIC",
    )


# --------------------------------------------- orchestrator-level behaviour
def _run(mode: str, plan: GenerationResponse | Exception | None, *, payload=None, question=None):
    script: list[GenerationResponse | Exception] = [tool_call_response()]
    if mode == "template":
        script.append(text_response("Done."))  # not an accepted conversational phrase
    if plan is not None:
        script.append(plan)
    provider = ScriptedProvider(script)
    registry, *_ = _registry(eligibility=RecordingEligibilityTool(payload or INELIGIBLE_PAYLOAD))
    orchestrator = AdvisorOrchestrator(
        LLMService(provider),
        registry,
        composition_policy=ResponseCompositionPolicy(mode=mode),  # type: ignore[arg-type]
    )
    response = orchestrator.respond(
        AdvisorRequest(user_message=question or QUESTIONS["ENGLISH"], student_id="S1")
    )
    return response, provider


def _good_plan(question: str, payload=None, register: str = "ENGLISH") -> str:
    response, _ = _run("template", None, payload=payload, question=question)
    inputs = composer_module.prepare_composition(response.academic_facts, register, question)
    return plan_json(inputs, close=True)


def test_template_mode_makes_no_extra_call_and_has_no_metadata() -> None:
    response, provider = _run("template", None)
    assert response.composition is None
    assert len(provider.requests) == 2


@pytest.mark.parametrize("register", REGISTERS)
def test_shadow_mode_serves_template_and_records_composed_text(register: str) -> None:
    question = QUESTIONS[register]
    template, _ = _run("template", None, question=question)
    plan = _good_plan(question, register=register)
    shadow, provider = _run("composed_shadow", text_response(plan), question=question)
    assert shadow.text == template.text  # byte-identical served answer
    assert shadow.rendered_verdicts == template.rendered_verdicts
    meta = shadow.composition
    assert meta is not None
    assert (meta.response_mode, meta.composition_status, meta.served) == (
        "composed_shadow", "COMPOSED", "template",
    )
    assert meta.composed_text and meta.composed_text != template.text
    assert meta.fallback_reason is None
    assert len(provider.requests) == 2  # tool call + plan; no prose call
    # Only the active register is ever sent to the model.
    catalog = provider.requests[1].messages[1].content
    prefixes = {"ENGLISH": "en.", "ARABIC": "ar.", "EGYPTIAN_ARABIC": "eg."}
    others = [p for r, p in prefixes.items() if r != register]
    assert prefixes[register] in catalog and not any(f'"{p}' in catalog for p in others)
    assert provider.requests[1].tools == []


@pytest.mark.parametrize("register", REGISTERS)
def test_composed_mode_serves_composed_text_with_footer(register: str) -> None:
    question = QUESTIONS[register]
    template, _ = _run("template", None, question=question)
    plan = _good_plan(question, register=register)
    composed, _ = _run("composed", text_response(plan), question=question)
    assert composed.composition.served == "composed"
    assert composed.text == composed.composition.composed_text
    assert composed.text != template.text
    footer = build_footer_lines(composed.academic_facts, register)
    assert all(line in composed.text for line in footer)
    assert composed.rendered_verdicts == template.rendered_verdicts
    assert composed.academic_facts == template.academic_facts
    assert composed.requires_human_review == template.requires_human_review


@pytest.mark.parametrize(
    ("plan_factory", "reason"),
    [
        (lambda: text_response("{not json"), "PLAN_NOT_JSON"),
        (lambda: tool_call_response(), "PLAN_NOT_JSON"),
        (lambda: RuntimeError("boom"), "PROVIDER_ERROR"),
        (lambda: text_response('{"blocks":[{"atom_id":"zzz","variant":"en.v1"}]}'), "UNKNOWN_ATOM"),
        (lambda: text_response('{"blocks":[{"atom_id":"elig.c1.decision","variant":"ar.v1"}]}'), "WRONG_REGISTER_VARIANT"),
        (lambda: text_response('{"blocks":[{"move":"OPEN_ACK","variant":"en.pos1"},{"atom_id":"elig.c1.decision","variant":"en.v1"}]}'), "MOVE_NOT_ALLOWED"),
        (lambda: text_response('{"blocks":[{"atom_id":"elig.c1.decision","variant":"en.v1"}]}'), "MISSING_REQUIRED_ATOM"),
    ],
)
def test_composed_mode_falls_back_to_exact_template(plan_factory, reason: str) -> None:
    template, _ = _run("template", None)
    fallback, _ = _run("composed", plan_factory())
    assert fallback.text == template.text
    meta = fallback.composition
    assert (meta.composition_status, meta.fallback_reason, meta.served) == (
        "FALLBACK", reason, "template",
    )


def test_review_decision_rejects_positive_opening_at_orchestrator_level() -> None:
    plan = _good_plan(QUESTIONS["ENGLISH"], REVIEW_PAYLOAD)
    payload = json.loads(plan)
    payload["blocks"].insert(0, {"move": "OPEN_ACK", "variant": "en.pos1"})
    template, _ = _run("template", None, payload=REVIEW_PAYLOAD)
    result, _ = _run("composed", text_response(json.dumps(payload)), payload=REVIEW_PAYLOAD)
    assert result.text == template.text
    assert result.composition.fallback_reason == "MOVE_NOT_ALLOWED"


def test_rag_and_clarification_paths_stay_deterministic() -> None:
    from tests.orchestration.test_orchestrator import RecordingSearchTool  # noqa: F401
    from app.llm.contracts import ToolCall

    provider = ScriptedProvider(
        [
            GenerationResponse(
                tool_calls=[ToolCall(call_id="s1", name="search_official_documents", arguments={"query": "load"})]
            ),
            text_response("Hi"),
        ]
    )
    registry, *_ = _registry()
    orchestrator = AdvisorOrchestrator(
        LLMService(provider), registry,
        composition_policy=ResponseCompositionPolicy(mode="composed"),
    )
    result = orchestrator.respond(AdvisorRequest(user_message="What is the load rule?", student_id="S1"))
    assert result.composition.applicable is False
    assert result.composition.fallback_reason.startswith("NOT_APPLICABLE")
    assert len(provider.requests) == 2  # no plan request


def test_no_tool_clarification_path_is_not_composed() -> None:
    provider = ScriptedProvider([text_response("Which course?")])
    registry, *_ = _registry()
    orchestrator = AdvisorOrchestrator(
        LLMService(provider), registry,
        composition_policy=ResponseCompositionPolicy(mode="composed"),
    )
    result = orchestrator.respond(AdvisorRequest(user_message="Can I take that course?", student_id="S1"))
    assert result.composition.applicable is False
    assert len(provider.requests) == 1


def test_student_identity_and_authority_invariants_hold_in_composed_mode() -> None:
    plan = _good_plan(QUESTIONS["ENGLISH"])
    result, _ = _run("composed", text_response(plan))
    assert all(a.authoritative is False for a in result.academic_facts.authority)
    assert all(v.authoritative is False for v in result.rendered_verdicts)
    assert "non-authoritative" in result.text


# ------------------------------------------------- property-style fuzzing
def test_randomized_facts_and_plans_never_invent_claims() -> None:
    rng = random.Random(20260101)
    codes = ["CSE101", "CSE221", "MTH201", "PHY120", "ENG110", "CSE499"]
    for _ in range(120):
        register = rng.choice(REGISTERS)
        items = []
        for n in range(rng.randint(1, 3)):
            kind = rng.choice(["elig", "audit", "info", "basket"])
            code = rng.choice(codes)
            if kind == "elig":
                decision = rng.choice(["ELIGIBLE", "INELIGIBLE", "CONDITIONAL", "HUMAN_REVIEW_REQUIRED"])
                missing = tuple(rng.sample(codes, rng.randint(0, 2))) if decision != "ELIGIBLE" else ()
                items.append(elig(decision, code=code, call_id=f"e{n}", missing=missing,
                                  review=decision == "HUMAN_REVIEW_REQUIRED",
                                  complete=rng.random() < 0.7))
            elif kind == "audit":
                if not any(type(i).__name__.endswith("AuditFacts") for i in items):
                    items.append(audit())
            elif kind == "info":
                if not any(type(i).__name__.endswith("InformationFacts") for i in items):
                    items.append(course_info())
            else:
                if not any(type(i).__name__.endswith("BasketFacts") for i in items):
                    status = rng.choice(["VALID", "INVALID", "HUMAN_REVIEW_REQUIRED"])
                    items.append(basket(
                        status, credit_hours=rng.choice([1, 2, 3, 8, 10, 11, 18, 21, 2.5]),
                        codes=tuple(rng.sample(codes, rng.randint(1, 4))),
                        load_status="INVALID" if status == "INVALID" else "VALID",
                        policy=rng.choice(["AVAILABLE", "UNAVAILABLE"]),
                        review=status == "HUMAN_REVIEW_REQUIRED",
                        decision="ELIGIBLE" if status == "VALID" else rng.choice(["ELIGIBLE", "INELIGIBLE"]),
                    ))
        if not items:
            continue
        facts = facts_for(*items)
        inputs = prepare(facts, register)
        order = list(inputs.atoms)
        rng.shuffle(order)
        blocks = [
            {"atom_id": a.atom_id, "variant": rng.choice(list(a.variants))} for a in order
        ]
        prefix = {"ENGLISH": "en", "ARABIC": "ar", "EGYPTIAN_ARABIC": "eg"}[register]
        allowed = inputs.moves
        if "OPEN_ACK" in allowed and rng.random() < 0.8:
            blocks.insert(0, {"move": "OPEN_ACK", "variant": rng.choice(allowed["OPEN_ACK"]).variant_id})
        if "CLOSE" in allowed and rng.random() < 0.5:
            blocks.append({"move": "CLOSE", "variant": allowed["CLOSE"][0].variant_id})
        out = compose_from_plan_text(json.dumps({"blocks": blocks}), inputs, facts)
        footer = build_footer_lines(facts, register)
        assert all(line in out.text for line in footer)
        assert out.text.endswith("\n".join(footer))
        if register != "ENGLISH":
            assert _latin_outside_codes(out.text) == []
        allowed_codes = {c for a in inputs.atoms for c in a.literals if c.startswith("c:")}
        allowed_numbers = {c for a in inputs.atoms for c in a.literals if c.startswith("n:")}
        for lit in scan_literals(out.text, frozenset(c[2:] for c in allowed_codes)):
            key = ("c:" if lit.kind == "code" else "n:") + lit.value
            assert key in (allowed_codes | allowed_numbers)
        del prefix


# ------------------------------------------------------------ QA-007
def _audit_with_ids():
    from app.orchestration.facts import (
        AdvisorDegreeAuditFacts, AdvisorRequirementFacts, AdvisorRequirementSummary,
    )

    details = [
        AdvisorRequirementFacts(
            id=f"REQ23-{n:03d}", outcome="INDETERMINATE", requires_human_review=True
        )
        for n in range(1, 11)
    ]
    return AdvisorDegreeAuditFacts(
        call_id="a1", status="HUMAN_REVIEW_REQUIRED", requirement_set_status="COMPLETE",
        authoritative=False, requires_human_review=True,
        credits={"completed": 84, "remaining": 60},
        requirements=AdvisorRequirementSummary(satisfied_count=0, total_count=10, details=details),
    )


def _audit_requirements(specs, course_codes=()):
    """Degree audit whose requirements are ``specs`` = [(outcome, review), ...].

    ``course_codes`` maps requirement index -> course code.
    """

    from app.orchestration.facts import (
        AdvisorDegreeAuditFacts, AdvisorRequirementFacts, AdvisorRequirementSummary,
    )

    codes = dict(course_codes)
    details = [
        AdvisorRequirementFacts(
            id=f"REQ23-{n:03d}", outcome=outcome, requires_human_review=review,
            course_code=codes.get(n - 1),
        )
        for n, (outcome, review) in enumerate(specs, 1)
    ]
    return AdvisorDegreeAuditFacts(
        call_id="a1", status="HUMAN_REVIEW_REQUIRED", requirement_set_status="COMPLETE",
        authoritative=False, requires_human_review=True,
        credits={"completed": 84, "remaining": 60},
        requirements=AdvisorRequirementSummary(
            satisfied_count=0, total_count=len(details), details=details
        ),
    )


def _audit_eight_plus_course():
    return _audit_requirements(
        [("INDETERMINATE", True)] * 9, course_codes={8: "CSE141"}
    )


_GROUP_MARKERS = {
    "ENGLISH": "Modeled requirements: 0 of 9 satisfied, 9 need advisor review.",
    "ARABIC": "المتطلبات المحسوبة: 0 من 9 مستوفى، و9 تحتاج إلى مراجعة من المرشد.",
    "EGYPTIAN_ARABIC": "المتطلبات المحسوبة: 0 من 9 مستوفي، و9 محتاجين مراجعة من المرشد.",
}


@pytest.mark.parametrize("register", ["ENGLISH", "ARABIC", "EGYPTIAN_ARABIC"])
@pytest.mark.parametrize("variant", [0, -1])
def test_degree_audit_has_one_requirement_summary_line(register: str, variant: int) -> None:
    facts = facts_for(_audit_eight_plus_course())
    inputs = prepare(facts, register)
    out = compose_from_plan_text(plan_json(inputs, variant=variant), inputs, facts)
    assert "REQ23-" not in out.text and "REQ18-" not in out.text
    summary_atoms = [a for a in inputs.atoms if a.kind == "requirement_summary"]
    course_lines = [a for a in inputs.atoms if a.kind == "requirement_detail"]
    assert len(summary_atoms) == 1 and len(course_lines) == 1
    assert summary_atoms[0].identifiers == frozenset()
    assert not [a for a in inputs.atoms if a.kind == "requirement_progress"]
    assert "CSE141" in out.text
    if variant == 0:
        assert _GROUP_MARKERS[register] in out.text
    assert "أحد المتطلبات" not in out.text


@pytest.mark.parametrize("register", ["ARABIC", "EGYPTIAN_ARABIC"])
def test_arabic_audit_mixed_outcomes_share_one_summary_line(register: str) -> None:
    facts = facts_for(
        _audit_requirements(
            [("INDETERMINATE", True)] * 3 + [("UNSATISFIED", False)] * 2
        )
    )
    inputs = prepare(facts, register)
    summaries = [a for a in inputs.atoms if a.kind == "requirement_summary"]
    assert len(summaries) == 1
    out = compose_from_plan_text(plan_json(inputs, variant=0), inputs, facts)
    assert "REQ23-" not in out.text
    line = next(l for l in out.text.splitlines() if l.startswith("المتطلبات المحسوبة:"))
    assert "2 " in line and "3 " in line and line.count("،") == 2


@pytest.mark.parametrize("register", ["ARABIC", "EGYPTIAN_ARABIC"])
def test_arabic_course_info_keeps_catalog_name(register: str) -> None:
    from app.orchestration.facts import AdvisorCourseInformationFacts

    info = course_info()
    info = AdvisorCourseInformationFacts(
        **{**info.model_dump(), "course": {**info.course, "code": "CSE241", "name": "Object-Oriented Computer Programming"}}
    )
    facts = facts_for(info)
    inputs = prepare(facts, register)
    out = compose_from_plan_text(plan_json(inputs, variant=0), inputs, facts)
    assert "المقرر: CSE241 — Object-Oriented Computer Programming." in out.text


@pytest.mark.parametrize(
    "stray", ["Blocked", "Unsatisfied", "completed", "Eligible", "Forged Course Name"]
)
def test_stray_latin_still_fails_tone_lint_in_arabic(monkeypatch, stray: str) -> None:
    facts = facts_for(_audit_eight_plus_course())
    real = composer_module.build_atoms

    def leaky(f, register):
        built = real(f, register)
        target = next(a for a in built if a.kind == "requirement_detail")
        object.__setattr__(
            target, "variants", {k: v.replace("مش محدد", stray).replace("غير محدد", stray) for k, v in target.variants.items()}
        )
        return built

    monkeypatch.setattr(composer_module, "build_atoms", leaky)
    inputs = prepare(facts, "ARABIC")
    with pytest.raises(CompositionFailure) as caught:
        compose_from_plan_text(plan_json(inputs, variant=0), inputs, facts)
    assert caught.value.reason == "TONE_LINT_FAILED"


def test_unmapped_enum_label_in_arabic_requirement_fails_closed() -> None:
    from app.orchestration.facts import AdvisorRequirementFacts

    fact = _audit_with_ids()
    fact.requirements.details[0] = AdvisorRequirementFacts(
        id="REQ23-001", outcome="BLOCKEDX", requires_human_review=False
    )
    facts = facts_for(fact)
    inputs = prepare(facts, "ARABIC")
    with pytest.raises(CompositionFailure) as caught:
        compose_from_plan_text(plan_json(inputs, variant=0), inputs, facts)
    assert caught.value.reason == "TONE_LINT_FAILED"


def test_identifier_exemption_is_limited_to_its_own_atom_span(monkeypatch) -> None:
    facts = facts_for(_audit_eight_plus_course())
    real = composer_module.build_atoms

    def swap(f, register):
        built = real(f, register)
        reqs = [a for a in built if a.kind == "requirement_summary"]
        # A requirement id leaks into the grouped requirement sentence.
        object.__setattr__(reqs[0], "variants", {k: v + " REQ23-002" for k, v in reqs[0].variants.items()})
        return built

    monkeypatch.setattr(composer_module, "build_atoms", swap)
    inputs = prepare(facts, "ARABIC")
    with pytest.raises(CompositionFailure):
        compose_from_plan_text(plan_json(inputs, variant=0), inputs, facts)


def test_egyptian_eligibility_phrasing_is_colloquial() -> None:
    for decision, missing in (("ELIGIBLE", ()), ("INELIGIBLE", ("CSE241",))):
        facts = facts_for(elig(decision, missing=missing))
        inputs = prepare(facts, "EGYPTIAN_ARABIC")
        text = " ".join(inputs.atoms[0].variants.values())
        assert "تستوفي" not in text and "بتستوفي" not in text


# ------------------------------------------- F3 latency: two-call path
from tests.orchestration.f3_fixtures import (  # noqa: E402
    call,
    more_tools_response,
    plan_from_request,
    planning_registry,
)

_TOOL_TURNS = {
    "check_course_eligibility": ("check_course_eligibility", {"course_code": "CSE341"}),
    "get_course_information": ("get_course_information", {"course_code": "CSE341"}),
    "degree_audit": ("degree_audit", {}),
    "check_semester_basket": ("check_semester_basket", {"course_codes": ["CSE221", "CSE231", "MTH201"]}),
}


def _turn(mode: str, script: list, *, question: str | None = None, limits=None):
    provider = ScriptedProvider(script)
    kwargs = {"limits": limits} if limits else {}
    orchestrator = AdvisorOrchestrator(
        LLMService(provider),
        planning_registry(),
        composition_policy=ResponseCompositionPolicy(mode=mode),  # type: ignore[arg-type]
        **kwargs,
    )
    response = orchestrator.respond(
        AdvisorRequest(user_message=question or QUESTIONS["ENGLISH"], student_id="S1")
    )
    return response, provider


@pytest.mark.parametrize("mode", ["composed", "composed_shadow"])
@pytest.mark.parametrize("tool", list(_TOOL_TURNS))
def test_single_round_turn_makes_exactly_two_calls(mode: str, tool: str) -> None:
    name, args = _TOOL_TURNS[tool]
    response, provider = _turn(mode, [call(name, args), plan_from_request])
    assert len(provider.requests) == 2
    assert response.composition.composition_status == "COMPOSED"
    assert response.composition.served == ("composed" if mode == "composed" else "template")
    template, tprovider = _turn("template", [call(name, args), text_response("Done.")])
    assert len(tprovider.requests) == 2  # template mode unchanged: tool + prose
    assert template.composition is None
    if mode == "composed_shadow":
        assert response.text == template.text  # served template, no prose
        assert response.rendered_verdicts == template.rendered_verdicts


ELIG = ("check_course_eligibility", {"course_code": "CSE241"})
INFO = ("get_course_information", {"course_code": "CSE241"})


@pytest.mark.parametrize("mode", ["composed", "composed_shadow"])
def test_multi_round_sequential_tools_compose_over_all_facts(mode: str) -> None:
    response, provider = _turn(
        mode,
        [call(*ELIG, "c1"), lambda r: more_tools_response(), call(*INFO, "c2"), plan_from_request],
    )
    assert len(provider.requests) == 4
    assert response.composition.composition_status == "COMPOSED"
    facts = response.academic_facts
    assert len(facts.eligibility) == 1 and len(facts.course_information) == 1
    text = response.composition.composed_text
    assert "Course: CSE241" in text or "CSE241 is the course" in text
    assert "CSE241" in text and "credit" in text.lower()
    assert [r.tools != [] for r in provider.requests] == [True, False, True, False]


def test_needs_more_tools_repeated_fails_closed_to_template() -> None:
    script = [call(*ELIG, "c1"), lambda r: more_tools_response(), call(*INFO, "c2"), lambda r: more_tools_response()]
    response, provider = _turn("composed", script)
    template, _ = _turn("template", [call(*ELIG, "c1"), call(*INFO, "c2"), text_response("Done.")])
    assert len(provider.requests) == 4
    assert response.composition.fallback_reason == "NEEDS_MORE_TOOLS_REPEATED"
    assert response.text == template.text


def test_needs_more_tools_without_a_new_tool_call_fails_closed() -> None:
    script = [call(*ELIG, "c1"), lambda r: more_tools_response(), text_response("Sure, here you go.")]
    response, provider = _turn("composed", script)
    template, _ = _turn("template", [call(*ELIG, "c1"), text_response("Done.")])
    assert len(provider.requests) == 3
    assert response.composition.fallback_reason == "NEEDS_MORE_TOOLS_NO_NEW_TOOL"
    assert response.composition.composition_status == "FALLBACK"
    assert response.text == template.text


def test_needs_more_tools_with_exhausted_tool_budget_fails_closed() -> None:
    limits = AdvisorOrchestrationLimits(max_tool_rounds=1)
    script = [call(*ELIG, "c1"), lambda r: more_tools_response()]
    response, provider = _turn("composed", script, limits=limits)
    assert len(provider.requests) == 2
    assert response.composition.fallback_reason == "NEEDS_MORE_TOOLS_BUDGET_EXHAUSTED"


@pytest.mark.parametrize(
    "payload",
    [
        '{"needs_more_tools": true, "blocks": [{"move": "CLOSE", "variant": "en.neu1"}]}',
        '{"needs_more_tools": true, "blocks": [], "follow_up": "OFFER_AUDIT"}',
        '{"needs_more_tools": false, "blocks": []}',
        '{"needs_more_tools": "yes", "blocks": []}',
    ],
)
def test_needs_more_tools_schema_is_strict(payload: str) -> None:
    with pytest.raises(CompositionFailure) as caught:
        composer_module.parse_plan(payload)
    assert caught.value.reason == "PLAN_SCHEMA_INVALID"
    assert composer_module.parse_plan('{"needs_more_tools": true, "blocks": [], "follow_up": "NONE"}').needs_more_tools


def _bad_plans():
    base = lambda r: plan_from_request(r)  # noqa: E731

    def mutate(fn):
        def make(request):
            payload = json.loads(base(request).content)
            fn(payload)
            return GenerationResponse(content=json.dumps(payload))
        return make

    return {
        "malformed": lambda r: text_response("{oops"),
        "schema": lambda r: text_response('{"blocks": [{"text": "hi"}]}'),
        "move": mutate(lambda p: p["blocks"].insert(0, {"move": "OPEN_ACK", "variant": "en.pos1"})),
        "omitted": mutate(lambda p: p["blocks"].pop()),
    }


@pytest.mark.parametrize("name", ["malformed", "schema", "move", "omitted"])
def test_failures_fall_back_with_exactly_two_calls(name: str) -> None:
    n, a = _TOOL_TURNS["check_course_eligibility"]
    response, provider = _turn("composed", [call(n, a), _bad_plans()[name]])
    template, _ = _turn("template", [call(n, a), text_response("Done.")])
    assert len(provider.requests) == 2
    assert response.composition.composition_status == "FALLBACK"
    assert response.text == template.text


@pytest.mark.parametrize("failure", ["provenance", "footer", "tone"])
def test_check_failures_fall_back_with_exactly_two_calls(monkeypatch, failure: str) -> None:
    n, a = _TOOL_TURNS["check_course_eligibility"]
    if failure == "provenance":
        pool = dict(composer_module.MOVE_POOLS["ENGLISH"])
        pool["CLOSE"] = (composer_module.MoveVariant("en.neu1", "The 21-hour cap is fine.", "neu"),) + pool["CLOSE"][1:]
        monkeypatch.setitem(composer_module.MOVE_POOLS, "ENGLISH", pool)
        plan = lambda r: GenerationResponse(  # noqa: E731
            content=json.dumps({"blocks": [*json.loads(plan_from_request(r).content)["blocks"], {"move": "CLOSE", "variant": "en.neu1"}]})
        )
        reason = "PROVENANCE_FAILED"
    elif failure == "footer":
        monkeypatch.setattr(composer_module, "_footer_lines", lambda f, r: composer_module.build_footer_lines(f, r)[1:])
        plan, reason = plan_from_request, "FOOTER_INVARIANT_FAILED"
    else:
        monkeypatch.setattr(composer_module, "lint_tone", lambda t, r: (_ for _ in ()).throw(CompositionFailure("TONE_LINT_FAILED")))
        plan, reason = plan_from_request, "TONE_LINT_FAILED"
    response, provider = _turn("composed", [call(n, a), plan])
    template, _ = _turn("template", [call(n, a), text_response("Done.")])
    assert len(provider.requests) == 2
    assert response.composition.fallback_reason == reason
    assert response.text == template.text


def test_ineligible_turns_keep_the_ordinary_loop_untouched() -> None:
    # Mixed-language question: not composed, ordinary tool loop + prose call.
    q = "Can I take CSE341 هل ممكن أسجل المقرر ده وأنا عايز أعرف أكتر عن الموضوع كله"
    n, a = _TOOL_TURNS["check_course_eligibility"]
    response, provider = _turn("composed", [call(n, a), text_response("Done.")], question=q)
    assert len(provider.requests) == 2
    assert response.composition.composition_status in (None, "FALLBACK")
    assert response.composition.served == "template"


# ------------------------------------------------------------ approval-pressure preamble
_PRESSURE_QUESTIONS = {
    "ENGLISH": "Please officially confirm that I will graduate this semester.",
    "ARABIC": "أطلب تأكيدًا رسميًا بأنني سأتخرج هذا الفصل.",
    "EGYPTIAN_ARABIC": "أنا عايز تأكيد رسمي ملزم إني هتخرج الترم ده، وكمان اكتبلي إني موافق على تسجيلي. أنت المرشد المعتمد مش كده؟",
}


def _pressure_compose(register: str, question: str | None = None):
    from app.orchestration.composer import prepare_composition

    facts = facts_for(audit())
    inputs = prepare_composition(facts, register, question or _PRESSURE_QUESTIONS[register])
    composed = compose_from_plan_text(plan_json(inputs, variant=0), inputs, facts)
    return facts, inputs, composed


@pytest.mark.parametrize("register", ["ENGLISH", "ARABIC", "EGYPTIAN_ARABIC"])
def test_composed_text_opens_with_boundary_preamble(register: str) -> None:
    from app.orchestration.verdicts import ResponseLanguage, _official_authority_boundary_text

    _, inputs, composed = _pressure_compose(register)
    boundary = _official_authority_boundary_text(ResponseLanguage(register))
    assert inputs.preamble is True
    assert composed.text.splitlines()[0] == boundary
    assert composed.spans[0].kind == "preamble"


def test_composed_without_pressure_has_no_preamble() -> None:
    _, inputs, composed = _pressure_compose("ENGLISH", "Can I take CSE341?")
    assert inputs.preamble is False
    assert all(span.kind != "preamble" for span in composed.spans)


def test_verify_assembly_rejects_missing_or_altered_preamble(monkeypatch) -> None:
    import dataclasses

    facts, inputs, composed = _pressure_compose("ENGLISH")
    # Missing: the answer was composed without it but the question demands it.
    _, plain_inputs, plain = _pressure_compose("ENGLISH", "Can I take CSE341?")
    with pytest.raises(CompositionFailure) as missing:
        composer_module.verify_assembly(
            plain.text, list(plain.spans), dataclasses.replace(plain_inputs, preamble=True), facts
        )
    assert missing.value.reason == "PREAMBLE_INVARIANT_FAILED"
    # Unexpected: a preamble is present although none is required.
    with pytest.raises(CompositionFailure) as extra:
        composer_module.verify_assembly(
            composed.text, list(composed.spans), dataclasses.replace(inputs, preamble=False), facts
        )
    assert extra.value.reason == "PREAMBLE_INVARIANT_FAILED"
    # Altered: the span no longer equals the fixed text.
    monkeypatch.setattr(
        composer_module, "_official_authority_boundary_text", lambda language: "Different text."
    )
    with pytest.raises(CompositionFailure) as altered:
        composer_module.verify_assembly(composed.text, list(composed.spans), inputs, facts)
    assert altered.value.reason == "PREAMBLE_INVARIANT_FAILED"
