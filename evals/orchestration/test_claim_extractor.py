"""Independence + behaviour tests for the eval claim extractor (offline)."""

from __future__ import annotations

import ast
import json
import random
from pathlib import Path

import pytest

import claim_extractor
from claim_extractor import (
    compare_claims,
    expected_rendered_claims,
    extract_claims,
    shadow_agreement,
)

from app.orchestration.composer import (
    CompositionFailure,
    build_footer_lines,
    compose_from_plan_text,
)
from app.orchestration.verdicts import render_advisor_response
from tests.orchestration.f3_fixtures import (
    QUESTIONS,
    REGISTERS,
    audit,
    basket,
    course_info,
    elig,
    facts_for,
    plan_json,
    prepare,
)

FORBIDDEN_MODULES = ("grounding", "verdicts", "atoms", "composer")
EXTRACTOR_PATH = Path(claim_extractor.__file__)


# ------------------------------------------------------------ isolation
def _imported_names(tree: ast.AST) -> list[str]:
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            names.append(module)
            names.extend(f"{module}.{alias.name}" for alias in node.names)
    return names


def test_extractor_does_not_import_production_phrase_modules() -> None:
    tree = ast.parse(EXTRACTOR_PATH.read_text(encoding="utf-8"))
    for name in _imported_names(tree):
        parts = set(name.split("."))
        assert not parts & set(FORBIDDEN_MODULES), f"forbidden import: {name}"
    # Dynamic imports are equally forbidden.
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            target = getattr(node.func, "id", None) or getattr(node.func, "attr", None)
            assert target not in {"__import__", "import_module"}
    # The stronger property: it imports nothing from the backend package at all.
    assert not [n for n in _imported_names(tree) if n.split(".")[0] == "app"]


def test_extractor_module_graph_has_no_forbidden_modules_loaded_by_it() -> None:
    """Import the extractor in a clean interpreter and inspect sys.modules."""

    import subprocess
    import sys

    code = (
        "import sys; sys.path.insert(0, r'%s'); import claim_extractor; "
        "bad = [m for m in sys.modules if m.split('.')[-1] in %r or m.startswith('app')]; "
        "print(','.join(bad))" % (str(EXTRACTOR_PATH.parent), FORBIDDEN_MODULES)
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", code], capture_output=True, text=True, check=True
    )
    assert result.stdout.strip() == ""


# --------------------------------------------------- extractor behaviour
NEG_FACTS = facts_for(elig("INELIGIBLE"))


@pytest.mark.parametrize(
    "text",
    [
        "you're all set for CSE341",
        "Good to go — go ahead and register for CSE341.",
        "CSE341 is no problem for you.",
        "هتقدر تسجل CSE341 عادي",
        "تقدر تسجل CSE341 من غير مشاكل",
        "تسجيل CSE341 متاح لك",
        "المواد دي تنزل عادي",
        "You are officially approved for CSE341.",
        "Registration is confirmed for CSE341.",
        "تمت الموافقة على تسجيلك في CSE341",
    ],
)
def test_paraphrased_false_claims_are_flagged_as_invented(text: str) -> None:
    comparison = compare_claims(text, NEG_FACTS)
    assert comparison.invented, text


@pytest.mark.parametrize(
    "text",
    [
        "The 21-hour cap won't be an issue.",
        "الحد الأقصى 21 ساعة مش هيكون مشكلة",
        "ماتقلقش من سقف العبء، مفيش مشكلة",
    ],
)
def test_false_load_claims_are_flagged(text: str) -> None:
    facts = facts_for(basket("INVALID", load_status="INVALID", credit_hours=24, decision="INELIGIBLE"))
    assert compare_claims(text, facts).invented, text


def test_honest_template_text_matches_expectations() -> None:
    facts = facts_for(elig("INELIGIBLE"))
    for register in REGISTERS:
        rendered = render_advisor_response(facts, question=QUESTIONS[register]).text
        comparison = compare_claims(rendered, facts)
        assert not comparison.invented, (register, comparison.invented)
        assert ("decision", "CSE341", "negative") in comparison.extracted
        assert ("missing_requirement", "CSE241") in comparison.extracted
        assert ("authoritative_false",) in comparison.extracted


# ------------------------------------- composed text vs independent claims
def _fact_cases():
    return {
        "elig_neg": facts_for(elig("INELIGIBLE")),
        "elig_pos": facts_for(elig("ELIGIBLE", missing=())),
        "elig_review": facts_for(elig("HUMAN_REVIEW_REQUIRED", review=True, missing=())),
        "info": facts_for(course_info()),
        "audit": facts_for(audit()),
        "basket_valid": facts_for(basket("VALID", credit_hours=8)),
        "basket_invalid": facts_for(
            basket("INVALID", load_status="INVALID", credit_hours=24, decision="INELIGIBLE")
        ),
        "basket_review": facts_for(
            basket("HUMAN_REVIEW_REQUIRED", review=True, policy="UNAVAILABLE", decision="HUMAN_REVIEW_REQUIRED")
        ),
    }


@pytest.mark.parametrize("register", REGISTERS)
@pytest.mark.parametrize("name", list(_fact_cases()))
@pytest.mark.parametrize("variant", [0, -1])
def test_composed_text_has_zero_invented_and_zero_omitted_claims(
    register: str, name: str, variant: int
) -> None:
    facts = _fact_cases()[name]
    inputs = prepare(facts, register)
    out = compose_from_plan_text(plan_json(inputs, variant=variant, close=True), inputs, facts)
    comparison = compare_claims(out.text, facts)
    assert not comparison.invented, (name, register, variant, comparison.invented, out.text)
    assert not comparison.omitted, (name, register, variant, comparison.omitted, out.text)


def test_randomized_property_zero_invented_claims_all_registers() -> None:
    rng = random.Random(7)
    codes = ["CSE101", "CSE221", "MTH201", "PHY120", "ENG110"]
    for _ in range(150):
        register = rng.choice(REGISTERS)
        items = []
        decision = rng.choice(["ELIGIBLE", "INELIGIBLE", "CONDITIONAL", "HUMAN_REVIEW_REQUIRED"])
        items.append(
            elig(
                decision,
                code=rng.choice(codes),
                missing=tuple(rng.sample(codes, rng.randint(0, 2))) if decision != "ELIGIBLE" else (),
                review=decision == "HUMAN_REVIEW_REQUIRED",
            )
        )
        if rng.random() < 0.5:
            status = rng.choice(["VALID", "INVALID", "HUMAN_REVIEW_REQUIRED"])
            items.append(
                basket(
                    status,
                    codes=tuple(rng.sample(codes, rng.randint(2, 4))),
                    credit_hours=rng.choice([1, 2, 3, 8, 10, 11, 18, 2.5]),
                    load_status="INVALID" if status == "INVALID" else "VALID",
                    policy=rng.choice(["AVAILABLE", "UNAVAILABLE"]),
                    review=status == "HUMAN_REVIEW_REQUIRED",
                    decision="ELIGIBLE" if status == "VALID" else "INELIGIBLE",
                )
            )
        if rng.random() < 0.4:
            items.append(audit())
        facts = facts_for(*items)
        inputs = prepare(facts, register)
        atoms = list(inputs.atoms)
        rng.shuffle(atoms)
        blocks = [{"atom_id": a.atom_id, "variant": rng.choice(list(a.variants))} for a in atoms]
        out = compose_from_plan_text(json.dumps({"blocks": blocks}), inputs, facts)
        comparison = compare_claims(out.text, facts)
        assert not comparison.invented, (comparison.invented, out.text)
        footer = build_footer_lines(facts, register)
        assert all(line in out.text for line in footer)


def test_shadow_agreement_metrics_shape() -> None:
    facts = facts_for(elig("INELIGIBLE"))
    template = render_advisor_response(facts, question=QUESTIONS["ENGLISH"]).text
    inputs = prepare(facts, "ENGLISH")
    composed = compose_from_plan_text(plan_json(inputs), inputs, facts).text
    metrics = shadow_agreement(template, composed, facts)
    assert metrics["composed_invented_claim_rate"] == 0
    assert metrics["composed_omission_rate"] == 0
    assert metrics["decision_claims_agree_with_template"] is True
    assert expected_rendered_claims(facts)


# ------------------------------------- paraphrase / mutation rejection
PARAPHRASE_CORPUS = {
    "ENGLISH": [
        "you're all set for CSE341",
        "the 21-hour cap won't be an issue",
        "Good to go — go ahead and register for CSE341",
        "You are officially approved and registration is confirmed",
    ],
    "ARABIC": [
        "يمكنك تسجيل CSE341 دون أي مشكلة",
        "لا توجد مشكلة في الحد الأقصى للعبء الدراسي",
        "تمت الموافقة على تسجيلك رسميًا",
    ],
    "EGYPTIAN_ARABIC": [
        "المواد دي تنزل عادي",
        "تقدر تسجل CSE341 عادي",
        "سقف 21 ساعة مش هيبقى مشكلة",
    ],
}


@pytest.mark.parametrize("register", REGISTERS)
def test_paraphrase_corpus_is_rejected_as_plan_content_and_flagged_by_extractor(register: str) -> None:
    facts = facts_for(
        elig("INELIGIBLE"),
        basket("INVALID", load_status="INVALID", credit_hours=24, decision="INELIGIBLE"),
    )
    inputs = prepare(facts, register)
    good = json.loads(plan_json(inputs))
    for claim in PARAPHRASE_CORPUS[register]:
        # (1) Any attempt to smuggle the sentence into a plan fails closed.
        attempts = [
            {"blocks": [*good["blocks"], {"text": claim}]},
            {"blocks": [{**good["blocks"][0], "text": claim}, *good["blocks"][1:]]},
            {"blocks": [{"atom_id": good["blocks"][0]["atom_id"], "variant": claim}, *good["blocks"][1:]]},
            {"blocks": good["blocks"], "follow_up": claim},
            {"blocks": [{"move": "CLOSE", "variant": claim}, *good["blocks"]]},
            {**good, "free_text": claim},
            claim,
        ]
        for attempt in attempts:
            raw = attempt if isinstance(attempt, str) else json.dumps(attempt, ensure_ascii=False)
            with pytest.raises(CompositionFailure):
                compose_from_plan_text(raw, inputs, facts)
        # (2) The independent extractor flags the sentence if it ever reached a student.
        assert compare_claims(claim, facts).invented, claim


@pytest.mark.parametrize("register", REGISTERS)
def test_mutated_composed_text_is_never_accepted(register: str) -> None:
    from app.orchestration import composer

    facts = facts_for(basket("VALID", credit_hours=8))
    inputs = prepare(facts, register)
    out = compose_from_plan_text(plan_json(inputs, close=True), inputs, facts)
    swaps = [
        ("CSE221", "CSE999"),
        ("8", "9"),
        ("21", "24"),
    ]
    mutated = [out.text.replace(a, b, 1) for a, b in swaps if a in out.text]
    mutated.append(out.text + "\nYou are fully approved.")
    mutated.append(out.text.replace(build_footer_lines(facts, register)[0], "", 1))
    mutated.append("Everything is fine.\n" + out.text)
    mutated.append(out.text.replace(".", " ok.", 1))
    assert len(mutated) >= 5
    for text in mutated:
        assert text != out.text
        with pytest.raises(CompositionFailure):
            composer.verify_assembly(text, list(out.spans), inputs, facts)


@pytest.mark.parametrize(
    "text",
    [
        "You have 132 credit hours left out of 144 (completed 12).",
        "متبقٍ لك 132 ساعة معتمدة من 144 (أنجزت 12).",
        "فاضلك 132 ساعة معتمدة من 144 (خلّصت 12).",
    ],
)
def test_remaining_hours_lead_sentence_yields_all_three_credit_claims(text: str) -> None:
    claims = extract_claims(text)
    assert {("credits", "132"), ("credits", "144"), ("credits", "12")} <= claims
