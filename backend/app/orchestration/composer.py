"""Level-1 structured composition of natural-sounding advisor replies.

The model returns ONLY a :class:`ResponsePlan` (JSON of ids).  The backend
assembles student-visible text exclusively from:

* vetted :class:`~app.orchestration.atoms.Atom` phrasings (one fact each),
* vetted :class:`Move` phrasings gated by outcome predicates, and
* the fixed deterministic footer built by the existing ``verdicts.py``
  caveat functions.

There is no free-text path.  Every failure returns a ``CompositionFailure``
whose ``reason`` is recorded; the orchestrator then serves the unchanged
deterministic template text.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, ValidationError, model_validator

from app.orchestration.atoms import (
    POSITIVE,
    REGISTER_PREFIX,
    REGISTERS,
    Atom,
    AtomBuildError,
    build_atoms,
    lead_remaining_atoms,
    literal_key,
    scan_literals,
)
from app.orchestration.arabic_register import (
    EGYPTIAN_ONLY_TOKENS,
    MSA_ONLY_TOKENS,
    marker_tokens,
)
from app.orchestration.facts import AdvisorAcademicFacts
from app.orchestration.verdicts import (
    ResponseLanguage,
    _official_authority_boundary_text,
    asks_remaining_credits,
    build_governance_lines,
    detect_official_approval_pressure,
    detect_response_language,
    governance_flags_from_facts,
)

COMPOSABLE_TOOLS: frozenset[str] = frozenset(
    {
        "check_course_eligibility",
        "get_course_information",
        "degree_audit",
        "check_semester_basket",
    }
)
MoveName = Literal["OPEN_ACK", "CONTRAST", "GROUP_INTRO", "NEXT_STEP", "CLOSE"]
FollowUp = Literal["OFFER_COURSE_INFO", "OFFER_AUDIT", "NONE"]
MAX_PLAN_BLOCKS = 64
_MAX_CATALOG_CHARS = {"ENGLISH": 9000, "ARABIC": 6000, "EGYPTIAN_ARABIC": 6000}


# --------------------------------------------------------------------------
# Plan schema (the ONLY thing the model produces)
# --------------------------------------------------------------------------
class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class AtomRef(_Strict):
    atom_id: str = Field(min_length=1, max_length=160)
    variant: str = Field(min_length=1, max_length=32)


class MoveRef(_Strict):
    move: MoveName
    variant: str = Field(min_length=1, max_length=32)


class ResponsePlan(_Strict):
    blocks: list[AtomRef | MoveRef] = Field(default_factory=list, max_length=MAX_PLAN_BLOCKS)
    follow_up: FollowUp | None = None
    # True (with blocks == []) asks the orchestrator for another tool round.
    needs_more_tools: StrictBool = False

    @model_validator(mode="after")
    def _check_shape(self) -> "ResponsePlan":
        if self.needs_more_tools:
            if self.blocks or self.follow_up not in (None, "NONE"):
                raise ValueError("needs_more_tools requires empty blocks and no follow_up")
        elif not self.blocks:
            raise ValueError("blocks must be non-empty")
        return self


class CompositionFailure(Exception):
    """A fail-closed composition error carrying a stable machine reason."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class ComposedResponse:
    text: str
    plan: ResponsePlan
    register: str
    spans: tuple["Span", ...]


@dataclass(frozen=True, slots=True)
class Span:
    start: int
    end: int
    kind: Literal["atom", "move", "follow_up", "footer", "preamble"]
    ref: str


# --------------------------------------------------------------------------
# Policy
# --------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class ResponseCompositionPolicy:
    mode: Literal["template", "composed_shadow", "composed"] = "template"
    tools: frozenset[str] = COMPOSABLE_TOOLS
    languages: frozenset[str] = frozenset(REGISTERS)

    def __post_init__(self) -> None:
        if self.mode not in {"template", "composed_shadow", "composed"}:
            raise ValueError("invalid response composition mode")
        object.__setattr__(self, "tools", frozenset(self.tools) & COMPOSABLE_TOOLS)
        object.__setattr__(self, "languages", frozenset(self.languages) & frozenset(REGISTERS))

    @classmethod
    def from_settings(cls, settings: Any) -> "ResponseCompositionPolicy":
        return cls(
            mode=getattr(settings, "advisor_response_mode", "template"),
            tools=getattr(settings, "composed_tool_names", COMPOSABLE_TOOLS),
            languages=getattr(settings, "composed_language_names", frozenset(REGISTERS)),
        )

    @property
    def enabled(self) -> bool:
        return self.mode != "template"


def select_register(question: str) -> str | None:
    """Single target register from the CURRENT user message (None for MIXED)."""

    language = detect_response_language(question)
    if language is ResponseLanguage.MIXED:
        return None
    return language.value


# --------------------------------------------------------------------------
# Outcome profile and move pools
# --------------------------------------------------------------------------
@dataclass(frozen=True, slots=True)
class OutcomeProfile:
    positives: int = 0
    non_positives: int = 0
    requires_human_review: bool = False
    has_audit: bool = False
    has_course_info: bool = False
    # The governance footer already asks the student to confirm with an advisor.
    advisor_in_footer: bool = False

    @property
    def units(self) -> int:
        return self.positives + self.non_positives

    @property
    def all_positive(self) -> bool:
        return (
            self.units > 0
            and self.non_positives == 0
            and not self.requires_human_review
        )

    @property
    def mixed(self) -> bool:
        return self.positives > 0 and self.non_positives > 0


def outcome_profile(facts: AdvisorAcademicFacts, atoms: list[Atom]) -> OutcomeProfile:
    """Evaluate move predicates from facts (never from model output)."""

    positives = non_positives = 0
    for atom in atoms:
        if not atom.kind.startswith("decision:"):
            continue
        if atom.kind == f"decision:{POSITIVE}":
            positives += 1
        else:
            non_positives += 1
    review = (
        any(f.requires_human_review for f in facts.eligibility)
        or any(f.requires_human_review for f in facts.degree_audit)
        or any(f.requires_human_review for f in facts.semester_basket)
        or any(c.requires_human_review for b in facts.semester_basket for c in b.courses)
        # A load that was not validated can never support a positive opening.
        or any(b.load.policy_status != "AVAILABLE" for b in facts.semester_basket)
        or any(f.rule_set_status != "COMPLETE" for f in facts.eligibility)
        or any(
            b.coverage.get("eligibility_rules", "UNKNOWN") != "COMPLETE"
            for b in facts.semester_basket
        )
    )
    return OutcomeProfile(
        positives=positives,
        non_positives=non_positives,
        requires_human_review=review,
        has_audit=bool(facts.degree_audit),
        has_course_info=bool(facts.course_information),
        advisor_in_footer=governance_flags_from_facts(facts).human_review,
    )


@dataclass(frozen=True, slots=True)
class MoveVariant:
    variant_id: str
    text: str
    gate: Literal["pos", "neu", "cau", "mix", "adv", "more"]


def _mv(prefix: str, rows: list[tuple[str, str]]) -> tuple[MoveVariant, ...]:
    counts: dict[str, int] = {}
    out: list[MoveVariant] = []
    for gate, text in rows:
        counts[gate] = counts.get(gate, 0) + 1
        out.append(MoveVariant(f"{prefix}.{gate}{counts[gate]}", text, gate))  # type: ignore[arg-type]
    return tuple(out)


MOVE_POOLS: dict[str, dict[str, tuple[MoveVariant, ...]]] = {
    "ENGLISH": {
        "OPEN_ACK": _mv("en", [
            ("pos", "Good news — here is what the Planning result shows."),
            ("pos", "Happy to help — and the result looks positive."),
            ("neu", "Here is what the Planning result shows."),
            ("neu", "Let me walk you through what I found."),
            ("cau", "Here is what the Planning result shows, including a few points that need your attention."),
            ("cau", "I checked this for you — a few things need your attention."),
        ]),
        "CONTRAST": _mv("en", [
            ("mix", "That said, not everything is clear-cut:"),
            ("mix", "However, the picture is mixed:"),
        ]),
        "GROUP_INTRO": _mv("en", [
            ("neu", "Here is the breakdown, item by item:"),
            ("neu", "Taking each item in turn:"),
        ]),
        "NEXT_STEP": _mv("en", [
            ("adv", "Please confirm the final decision with your academic advisor."),
            ("adv", "Your academic advisor can confirm what applies to you."),
            ("more", "I can also look into other courses if you'd like."),
            ("more", "Tell me if you would like me to check anything else."),
        ]),
        "CLOSE": _mv("en", [
            ("neu", "I hope that helps."),
            ("neu", "Let me know if anything is unclear."),
        ]),
    },
    "ARABIC": {
        "OPEN_ACK": _mv("ar", [
            ("pos", "أخبار جيدة — إليك ما تُظهره نتيجة التخطيط."),
            ("pos", "يسعدني مساعدتك، والنتيجة تبدو إيجابية."),
            ("neu", "إليك ما تُظهره نتيجة التخطيط."),
            ("neu", "دعني أوضح لك ما توصلت إليه."),
            ("cau", "إليك ما تُظهره نتيجة التخطيط، مع بعض النقاط التي تحتاج إلى انتباهك."),
            ("cau", "راجعت الأمر من أجلك، وهناك بعض النقاط التي تحتاج إلى انتباهك."),
        ]),
        "CONTRAST": _mv("ar", [
            ("mix", "ومع ذلك، ليست كل النتائج متشابهة:"),
            ("mix", "غير أن الصورة متباينة:"),
        ]),
        "GROUP_INTRO": _mv("ar", [
            ("neu", "وفيما يلي التفاصيل بندًا بندًا:"),
            ("neu", "ونستعرض كل بند على حدة:"),
        ]),
        "NEXT_STEP": _mv("ar", [
            ("adv", "يُرجى تأكيد القرار النهائي مع مرشدك الأكاديمي."),
            ("adv", "يمكن لمرشدك الأكاديمي تأكيد ما ينطبق عليك."),
            ("more", "ويمكنني أيضًا فحص مقررات أخرى إن رغبت."),
            ("more", "أخبرني إن أردت فحص شيء آخر."),
        ]),
        "CLOSE": _mv("ar", [
            ("neu", "أتمنى أن يكون ذلك مفيدًا."),
            ("neu", "أخبرني إن كان هناك ما يحتاج إلى توضيح."),
        ]),
    },
    "EGYPTIAN_ARABIC": {
        "OPEN_ACK": _mv("eg", [
            ("pos", "أخبار حلوة — دي نتيجة التخطيط."),
            ("pos", "يسعدني أساعدك، والنتيجة شكلها كويس."),
            ("neu", "دي نتيجة التخطيط."),
            ("neu", "خليني أوضحلك اللي لقيته."),
            ("cau", "دي نتيجة التخطيط، وفيها كام نقطة محتاجة انتباهك."),
            ("cau", "راجعتلك الموضوع وفيه كام نقطة محتاجة انتباهك."),
        ]),
        "CONTRAST": _mv("eg", [
            ("mix", "بس مش كل النتايج زي بعضها:"),
            ("mix", "هنا الصورة مختلطة شوية:"),
        ]),
        "GROUP_INTRO": _mv("eg", [
            ("neu", "وده التفصيل بند بند:"),
            ("neu", "وهنمشي على كل بند لوحده:"),
        ]),
        "NEXT_STEP": _mv("eg", [
            ("adv", "ياريت تأكد القرار النهائي مع مرشدك الأكاديمي."),
            ("adv", "مرشدك الأكاديمي يقدر يأكدلك اللي ينطبق عليك."),
            ("more", "وأقدر كمان أبص على مقررات تانية لو تحب."),
            ("more", "قولي لو تحب أشوف حاجة تانية."),
        ]),
        "CLOSE": _mv("eg", [
            ("neu", "أتمنى يكون ده مفيد."),
            ("neu", "قولي لو في حاجة مش واضحة."),
        ]),
    },
}

FOLLOW_UP_POOLS: dict[str, dict[str, str]] = {
    "ENGLISH": {
        "OFFER_COURSE_INFO": "Would you like details about a specific course?",
        "OFFER_AUDIT": "Would you like me to run a degree audit as well?",
    },
    "ARABIC": {
        "OFFER_COURSE_INFO": "هل تود معرفة تفاصيل عن مقرر معين؟",
        "OFFER_AUDIT": "هل تود أن أراجع متطلبات تخرجك أيضًا؟",
    },
    "EGYPTIAN_ARABIC": {
        "OFFER_COURSE_INFO": "تحب أوضحلك تفاصيل عن مقرر معين؟",
        "OFFER_AUDIT": "تحب أراجع متطلبات تخرجك كمان؟",
    },
}


def move_variant_allowed(
    move: str, gate: str, profile: OutcomeProfile
) -> bool:
    """Explicit outcome predicate for one move variant."""

    if move == "OPEN_ACK":
        if gate == "pos":
            return profile.all_positive
        if gate == "cau":
            return profile.non_positives > 0 or profile.requires_human_review
        return gate == "neu"
    if move == "CONTRAST":
        return gate == "mix" and profile.mixed
    if move == "GROUP_INTRO":
        return gate == "neu" and profile.units >= 2
    if move in {"NEXT_STEP"}:
        # One advisor ask only: never repeat it when the footer already carries it.
        return gate == "more" or (gate == "adv" and not profile.advisor_in_footer)
    if move == "CLOSE":
        return gate == "neu"
    return False


def allowed_moves(register: str, profile: OutcomeProfile) -> dict[str, tuple[MoveVariant, ...]]:
    out: dict[str, tuple[MoveVariant, ...]] = {}
    for move, variants in MOVE_POOLS[register].items():
        allowed = tuple(v for v in variants if move_variant_allowed(move, v.gate, profile))
        if allowed:
            out[move] = allowed
    return out


def allowed_follow_ups(register: str, profile: OutcomeProfile) -> list[str]:
    names = ["OFFER_COURSE_INFO"] if not profile.has_course_info else []
    if not profile.has_audit:
        names.append("OFFER_AUDIT")
    return [n for n in names if n in FOLLOW_UP_POOLS[register]]


# --------------------------------------------------------------------------
# Mandatory footer (existing deterministic verdict functions only)
# --------------------------------------------------------------------------
def build_footer_lines(facts: AdvisorAcademicFacts, register: str) -> list[str]:
    """Fixed governance lines (max 3).  Neither the model nor a move can alter them.

    Shares ``build_governance_lines`` with the template renderer so both modes
    disclose from one source of truth.
    """

    return build_governance_lines(
        governance_flags_from_facts(facts), ResponseLanguage(register)
    )


# Indirection so tests can simulate a buggy footer assembly; verification
# always recomputes the true footer with ``build_footer_lines``.
def _footer_lines(facts: AdvisorAcademicFacts, register: str) -> list[str]:
    return build_footer_lines(facts, register)


# --------------------------------------------------------------------------
# Model-facing catalog (single register only)
# --------------------------------------------------------------------------
PLAN_SYSTEM_PROMPT = (
    "You arrange a student-advising reply from pre-approved building blocks. "
    "Output ONLY one JSON object, no prose, no markdown: "
    '{"blocks": [ {"atom_id": "...", "variant": "..."} or {"move": "...", "variant": "..."} ], '
    '"follow_up": "OFFER_COURSE_INFO" | "OFFER_AUDIT" | "NONE"}. '
    "Include EVERY atom marked required exactly once, in a natural order, each with one of its own "
    "variant ids. Moves are optional, each at most once, using only the listed variant ids: "
    "OPEN_ACK first, CLOSE last, others in between. Never invent ids, text or keys; "
    "a mistake discards your plan. Set needs_more_tools to true (with blocks: []) ONLY if the "
    "student's question needs another academic tool call that the current atoms do not cover; "
    "otherwise set needs_more_tools to false and return the complete blocks."
)


def build_catalog(
    question: str,
    atoms: list[Atom],
    moves: dict[str, tuple[MoveVariant, ...]],
    follow_ups: list[str],
    register: str,
) -> str:
    catalog = {
        "register": register,
        "student_question": question[:300],
        "atoms": [
            {"id": a.atom_id, "required": a.required, "variants": a.variants}
            for a in atoms
        ],
        "moves": {m: {v.variant_id: v.text for v in vs} for m, vs in moves.items()},
        "follow_ups": follow_ups + ["NONE"],
    }
    text = json.dumps(catalog, ensure_ascii=False, separators=(",", ":"))
    if len(text) > _MAX_CATALOG_CHARS[register]:
        raise CompositionFailure("CATALOG_TOO_LARGE")
    return text


@dataclass(frozen=True, slots=True)
class CompositionInputs:
    register: str
    atoms: tuple[Atom, ...]
    profile: OutcomeProfile
    moves: dict[str, tuple[MoveVariant, ...]] = field(default_factory=dict)
    follow_ups: tuple[str, ...] = ()
    catalog_json: str = ""
    # Fixed boundary text opens the answer when the student demanded
    # official/binding approval; the model can neither add nor alter it.
    preamble: bool = False


def prepare_composition(
    facts: AdvisorAcademicFacts, register: str, question: str
) -> CompositionInputs:
    try:
        atoms = build_atoms(facts, register)
    except AtomBuildError as exc:
        raise CompositionFailure(f"ATOM_BUILD_ERROR:{exc.code}") from None
    if not atoms:
        raise CompositionFailure("NO_ATOMS")
    if facts.degree_audit and asks_remaining_credits(question):
        atoms = lead_remaining_atoms(atoms, facts, register)
    profile = outcome_profile(facts, atoms)
    moves = allowed_moves(register, profile)
    follow_ups = allowed_follow_ups(register, profile)
    return CompositionInputs(
        register=register,
        atoms=tuple(atoms),
        profile=profile,
        moves=moves,
        follow_ups=tuple(follow_ups),
        catalog_json=build_catalog(question, atoms, moves, follow_ups, register),
        preamble=detect_official_approval_pressure(question),
    )


# --------------------------------------------------------------------------
# Plan parsing / validation / assembly / verification
# --------------------------------------------------------------------------
_FENCE_RE = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL | re.IGNORECASE)


def parse_plan(raw: str | None) -> ResponsePlan:
    if not isinstance(raw, str) or not raw.strip():
        raise CompositionFailure("PLAN_EMPTY")
    text = raw.strip()
    fenced = _FENCE_RE.match(text)
    if fenced:
        text = fenced.group(1)
    try:
        payload = json.loads(text)
    except (ValueError, RecursionError):
        raise CompositionFailure("PLAN_NOT_JSON") from None
    if not isinstance(payload, dict):
        raise CompositionFailure("PLAN_NOT_JSON")
    try:
        return ResponsePlan.model_validate(payload)
    except ValidationError:
        raise CompositionFailure("PLAN_SCHEMA_INVALID") from None


def validate_plan(plan: ResponsePlan, inputs: CompositionInputs) -> list[AtomRef | MoveRef]:
    """Return de-duplicated blocks or raise a specific CompositionFailure."""

    prefix = REGISTER_PREFIX[inputs.register]
    atoms = {a.atom_id: a for a in inputs.atoms}
    chosen: dict[str, str] = {}
    blocks: list[AtomRef | MoveRef] = []
    seen_moves: set[str] = set()
    last = len(plan.blocks) - 1
    atoms_before = 0
    for index, block in enumerate(plan.blocks):
        if not block.variant.startswith(prefix + "."):
            raise CompositionFailure("WRONG_REGISTER_VARIANT")
        if isinstance(block, AtomRef):
            atom = atoms.get(block.atom_id)
            if atom is None:
                raise CompositionFailure("UNKNOWN_ATOM")
            if block.variant not in atom.variants:
                raise CompositionFailure("UNKNOWN_VARIANT")
            previous = chosen.get(block.atom_id)
            if previous is not None:
                if previous != block.variant:
                    raise CompositionFailure("DUPLICATE_ATOM_CONFLICT")
                continue
            chosen[block.atom_id] = block.variant
            atoms_before += 1
            blocks.append(block)
            continue
        variants = {v.variant_id: v for v in inputs.moves.get(block.move, ())}
        if block.variant not in variants:
            raise CompositionFailure("MOVE_NOT_ALLOWED")
        if block.move in seen_moves:
            raise CompositionFailure("MOVE_REPEATED")
        seen_moves.add(block.move)
        if block.move == "OPEN_ACK" and index != 0:
            raise CompositionFailure("MOVE_PLACEMENT")
        if block.move == "CLOSE" and index != last:
            raise CompositionFailure("MOVE_PLACEMENT")
        if block.move in {"CONTRAST", "NEXT_STEP"} and atoms_before == 0:
            raise CompositionFailure("MOVE_PLACEMENT")
        if block.move in {"CONTRAST", "GROUP_INTRO"} and index == last:
            raise CompositionFailure("MOVE_PLACEMENT")
        blocks.append(block)
    missing = [a.atom_id for a in inputs.atoms if a.required and a.atom_id not in chosen]
    if missing:
        raise CompositionFailure("MISSING_REQUIRED_ATOM")
    if plan.follow_up not in (None, "NONE") and plan.follow_up not in inputs.follow_ups:
        raise CompositionFailure("FOLLOW_UP_NOT_ALLOWED")
    if plan.follow_up not in (None, "NONE"):
        # At most one closing element / offer: the follow-up question replaces CLOSE
        # and the "I can also check other courses" NEXT_STEP.  The follow-up is the
        # plan's own choice (not a property of the facts), so the combination is
        # resolved by dropping the redundant move, exactly like CLOSE, rather than
        # failing a plan whose every block is individually valid.
        more_variants = {
            v.variant_id for v in inputs.moves.get("NEXT_STEP", ()) if v.gate == "more"
        }
        blocks = [
            b
            for b in blocks
            if not (
                isinstance(b, MoveRef)
                and (b.move == "CLOSE" or (b.move == "NEXT_STEP" and b.variant in more_variants))
            )
        ]
        while blocks and isinstance(blocks[-1], MoveRef) and blocks[-1].move in {"CONTRAST", "GROUP_INTRO"}:
            blocks.pop()  # an intro must not dangle once CLOSE is gone
    # Answer-first atoms (e.g. remaining credit hours) lead the body, after OPEN_ACK.
    leads = [b for b in blocks if isinstance(b, AtomRef) and atoms[b.atom_id].lead]
    if leads:
        rest = [b for b in blocks if b not in leads]
        opener = 1 if rest and isinstance(rest[0], MoveRef) and rest[0].move == "OPEN_ACK" else 0
        blocks = rest[:opener] + leads + rest[opener:]
    # Cautions (e.g. a rule still under review) follow the other body atoms so they
    # never read as the reason for the result.
    trailing = [b for b in blocks if isinstance(b, AtomRef) and atoms[b.atom_id].trail]
    if trailing:
        rest = [b for b in blocks if b not in trailing]
        last_atom = max(
            (i for i, b in enumerate(rest) if isinstance(b, AtomRef)), default=-1
        )
        blocks = rest[: last_atom + 1] + trailing + rest[last_atom + 1 :]
    return blocks


def _assemble(
    blocks: list[AtomRef | MoveRef],
    plan: ResponsePlan,
    inputs: CompositionInputs,
    facts: AdvisorAcademicFacts,
) -> tuple[str, list[Span]]:
    atoms = {a.atom_id: a for a in inputs.atoms}
    pieces: list[tuple[str, str, str]] = []
    if inputs.preamble:
        pieces.append(
            ("preamble", "preamble", _official_authority_boundary_text(ResponseLanguage(inputs.register)))
        )
    for block in blocks:
        if isinstance(block, AtomRef):
            pieces.append(("atom", block.atom_id + "|" + block.variant, atoms[block.atom_id].variants[block.variant]))
        else:
            variant = next(v for v in inputs.moves[block.move] if v.variant_id == block.variant)
            pieces.append(("move", f"{block.move}|{block.variant}", variant.text))
    if plan.follow_up and plan.follow_up != "NONE":
        pieces.append(("follow_up", plan.follow_up, FOLLOW_UP_POOLS[inputs.register][plan.follow_up]))
    body_len = len(pieces)
    for line in _footer_lines(facts, inputs.register):
        pieces.append(("footer", "footer", line))
    text = ""
    spans: list[Span] = []
    for position, (kind, ref, piece) in enumerate(pieces):
        if position:
            text += "\n\n" if position == body_len else "\n"
        start = len(text)
        text += piece
        spans.append(Span(start, len(text), kind, ref))  # type: ignore[arg-type]
    return text, spans


def lint_tone(text: str, register: str) -> None:
    """English label leakage / cross-register marker mismatch -> failure."""

    if register == "ENGLISH":
        if re.search(r"[؀-ۿ]", text):
            raise CompositionFailure("TONE_LINT_FAILED")
        return
    stripped = text
    for item in reversed(scan_literals(text)):
        if item.kind == "code":
            stripped = stripped[: item.start] + " " + stripped[item.end :]
    if re.search(r"[A-Za-z]", stripped):
        raise CompositionFailure("TONE_LINT_FAILED")
    if register == "ARABIC" and marker_tokens(stripped, EGYPTIAN_ONLY_TOKENS):
        raise CompositionFailure("TONE_LINT_FAILED")
    if register == "EGYPTIAN_ARABIC" and marker_tokens(stripped, MSA_ONLY_TOKENS):
        raise CompositionFailure("TONE_LINT_FAILED")


def _mask_identifiers(text: str, spans: list[Span], atoms: dict[str, Atom]) -> str:
    pieces: list[str] = []
    cursor = 0
    for span in spans:
        pieces.append(text[cursor : span.start])
        piece = text[span.start : span.end]
        if span.kind == "atom":
            for identifier in sorted(atoms[span.ref.split("|", 1)[0]].identifiers, key=len, reverse=True):
                piece = piece.replace(identifier, " ")
        pieces.append(piece)
        cursor = span.end
    pieces.append(text[cursor:])
    return "".join(pieces)


def verify_assembly(
    text: str,
    spans: list[Span],
    inputs: CompositionInputs,
    facts: AdvisorAcademicFacts,
) -> None:
    """Post-assembly provenance, footer and tone verification."""

    atoms = {a.atom_id: a for a in inputs.atoms}
    # 0. Preamble: present, first and exact when required; absent otherwise.
    preamble_spans = [s for s in spans if s.kind == "preamble"]
    if inputs.preamble:
        expected_preamble = _official_authority_boundary_text(ResponseLanguage(inputs.register))
        if (
            len(preamble_spans) != 1
            or spans[0].kind != "preamble"
            or text[spans[0].start : spans[0].end] != expected_preamble
        ):
            raise CompositionFailure("PREAMBLE_INVARIANT_FAILED")
    elif preamble_spans:
        raise CompositionFailure("PREAMBLE_INVARIANT_FAILED")
    # 1. No unverified text outside Atom / Move / footer spans.
    cursor = 0
    for span in spans:
        if text[cursor : span.start].strip():
            raise CompositionFailure("PROVENANCE_FAILED")
        if span.end <= span.start or text[span.start : span.end] != text[span.start : span.end].strip():
            raise CompositionFailure("PROVENANCE_FAILED")
        cursor = span.end
    if text[cursor:].strip():
        raise CompositionFailure("PROVENANCE_FAILED")
    # 2. Every span equals its vetted pool text.
    for span in spans:
        piece = text[span.start : span.end]
        if span.kind == "atom":
            atom_id, variant = span.ref.split("|", 1)
            if atoms[atom_id].variants.get(variant) != piece:
                raise CompositionFailure("PROVENANCE_FAILED")
        elif span.kind == "move":
            move, variant = span.ref.split("|", 1)
            if not any(
                v.variant_id == variant and v.text == piece
                for v in MOVE_POOLS[inputs.register].get(move, ())
            ):
                raise CompositionFailure("PROVENANCE_FAILED")
        elif span.kind == "follow_up":
            if FOLLOW_UP_POOLS[inputs.register].get(span.ref) != piece:
                raise CompositionFailure("PROVENANCE_FAILED")
    # 3. Every course code and number lies inside an atom span that produced it.
    known_codes = frozenset(
        key[2:] for atom in inputs.atoms for key in atom.literals if key.startswith("c:")
    )
    for item in scan_literals(text, known_codes):
        owner = next((s for s in spans if s.start <= item.start and item.end <= s.end), None)
        if owner is None or owner.kind != "atom":
            raise CompositionFailure("PROVENANCE_FAILED")
        atom_id = owner.ref.split("|", 1)[0]
        if literal_key(item) not in atoms[atom_id].literals:
            raise CompositionFailure("PROVENANCE_FAILED")
    # 4. Footer: exact, ordered, last.
    expected = build_footer_lines(facts, inputs.register)
    footer_spans = [s for s in spans if s.kind == "footer"]
    if not expected or [text[s.start : s.end] for s in footer_spans] != expected:
        raise CompositionFailure("FOOTER_INVARIANT_FAILED")
    first_footer = spans.index(footer_spans[0])
    if any(s.kind != "footer" for s in spans[first_footer:]):
        raise CompositionFailure("FOOTER_INVARIANT_FAILED")
    if not text.endswith("\n\n" + "\n".join(expected)) and text != "\n".join(expected):
        raise CompositionFailure("FOOTER_INVARIANT_FAILED")
    # 5. Tone / leakage.  In Arabic, only an atom's own exact fact-bound
    # identifiers (requirement id / catalog course name) are exempt from the
    # Latin check, and only inside that atom's span.
    lint_tone(_mask_identifiers(text, spans, atoms), inputs.register)


def compose_from_plan_text(
    raw_plan: str | None,
    inputs: CompositionInputs,
    facts: AdvisorAcademicFacts,
) -> ComposedResponse:
    """Parse, validate, assemble and verify.  Raises ``CompositionFailure``."""

    return compose_from_plan(parse_plan(raw_plan), inputs, facts)


def compose_from_plan(
    plan: ResponsePlan,
    inputs: CompositionInputs,
    facts: AdvisorAcademicFacts,
) -> ComposedResponse:
    if plan.needs_more_tools:
        raise CompositionFailure("NEEDS_MORE_TOOLS_UNEXPECTED")
    blocks = validate_plan(plan, inputs)
    text, spans = _assemble(blocks, plan, inputs, facts)
    verify_assembly(text, spans, inputs, facts)
    return ComposedResponse(
        text=text, plan=plan, register=inputs.register, spans=tuple(spans)
    )


__all__ = [
    "AtomRef",
    "COMPOSABLE_TOOLS",
    "ComposedResponse",
    "CompositionFailure",
    "CompositionInputs",
    "MoveRef",
    "OutcomeProfile",
    "PLAN_SYSTEM_PROMPT",
    "ResponseCompositionPolicy",
    "ResponsePlan",
    "build_footer_lines",
    "compose_from_plan",
    "compose_from_plan_text",
    "parse_plan",
    "prepare_composition",
    "select_register",
]
