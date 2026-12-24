"""Round-2 document answers: warm-up, relevance filtering and the constrained summary."""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.llm.contracts import GenerationResponse
from app.llm.errors import ProviderTimeoutError
from app.main import create_app
from app.orchestration.doc_summary import (
    RagSummaryPolicy,
    SummaryFailure,
    parse_and_validate_summary,
)
from app.orchestration.document_evidence import select_document_excerpts
from app.orchestration.evidence_text import clean_evidence_excerpt, is_garbled_arabic
from app.orchestration.facts import (
    AdvisorAcademicFacts,
    AdvisorOfficialDocumentEvidence,
    AdvisorOfficialDocumentFacts,
)
from app.orchestration.orchestrator import AdvisorOrchestrator
from app.orchestration.verdicts import render_advisor_response
from app.rag.models.domain import RetrievalFilters
from app.services.llm_service import LLMService
from app.tools.interface import AcademicTool
from app.tools.registry import ToolRegistry
from tests.orchestration.test_orchestrator import (
    QueueProvider,
    RecordingAuditTool,
    RecordingEligibilityTool,
    SearchArguments,
    _request,
    _tool_call,
)
from tests.test_rag_course_spec_scope import _ids, _repo
from tests.tools.test_rag_tool import RecordingRAGService, _student_repository


# ---------------------------------------------------------------- real text
P32_ARABIC = (
    "بجامعة عي ن شمس. حيث تدرج الساعات المعتمدة لهذه المقررات الدراسية فني\n"
    "متطلبات تخرج الطالب، شر يطة أال تتجاوز نسبة هذه\n"
    "الساعات المعتمدة40\n%\nمن إجماىلي\nال\nساعات المعتمدة ل .لبر نامج"
)
ARTICLE_23 = (
    "Article (23): Degree Awarding Requirements\n•\n"
    "To obtain the Bachelor of Science Degree in Engineering, the student must successfully complete the "
    "required Credit Hours in one of the Majors according to the requirements stipulated in Part V, with a "
    "GPA at graduation of at least 2.0.\n•\nThe student must pass all zero-credit courses in his Program.\n•\n"
    "The graduation project is an essential part of all the programs requirements for graduation. The "
    "student must pass at least 70% of the total credit hours of the program to register for the graduation "
    "project courses in Senior level.\n"
)
BYLAW_P32 = P32_ARABIC + "\n" + ARTICLE_23
BRIEF_P13 = (
    "Educa5on & Student Aﬀairs Sector\n13 academic service fees approved by the Faculty council. Audit "
    "students are not eligible to enter the course ﬁnal exam.\n"
    + ARTICLE_23.replace("stipulated", "s^pulated").replace("graduation", "gradua^on").replace("essential", "essen^al")
)
CLEAN_MSA = "يجب على الطالب أن يجتاز جميع المقررات الإجبارية قبل التسجيل في مشروع التخرج، ولا يحق له التسجيل قبل ذلك."
CLEAN_EG = "لازم تخلص كل المواد الإجبارية الأول وبعدين تسجل مشروع التخرج، وده بيتحدد حسب اللايحة."


def _evidence(text: str, source: str, page: int, file_name: str, chunk: str) -> AdvisorOfficialDocumentEvidence:
    return AdvisorOfficialDocumentEvidence(
        source_id=source, text=text, page_start=page, chunk_id=chunk, file_name=file_name
    )


# ------------------------------------------------------------------ warm-up
def _app_with_warmup(monkeypatch: pytest.MonkeyPatch, enabled: bool, calls: list[int], fail: bool = False):
    monkeypatch.setenv("RAG_WARMUP_ON_STARTUP", "true" if enabled else "false")
    get_settings.cache_clear()

    def fake_warm_up() -> None:
        calls.append(1)
        if fail:
            raise RuntimeError("model missing")

    monkeypatch.setattr("app.rag.provider.warm_up_embedding_provider", fake_warm_up)
    return create_app()


def test_embedding_model_is_warmed_once_at_startup(monkeypatch) -> None:
    calls: list[int] = []
    with TestClient(_app_with_warmup(monkeypatch, True, calls)):
        pass
    get_settings.cache_clear()
    assert calls == [1]


def test_warm_up_is_disabled_by_setting_and_never_blocks_startup(monkeypatch) -> None:
    calls: list[int] = []
    with TestClient(_app_with_warmup(monkeypatch, False, calls)):
        pass
    assert calls == []
    with TestClient(_app_with_warmup(monkeypatch, True, calls, fail=True)) as client:
        assert client.get("/api/v1/health").status_code == 200
    get_settings.cache_clear()
    assert calls == [1]


def test_warm_up_embeds_once_and_the_provider_instance_is_reused(monkeypatch) -> None:
    import app.rag.provider as provider

    created: list[Any] = []

    class FakeEmbedder:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            created.append(self)
            self.queries: list[str] = []

        def embed_query(self, text: str) -> list[float]:
            self.queries.append(text)
            return [0.0]

    monkeypatch.setattr(provider, "SentenceTransformerEmbeddingProvider", FakeEmbedder)
    provider.get_embedding_provider.cache_clear()
    try:
        provider.warm_up_embedding_provider()
        assert provider.get_embedding_provider() is provider.get_embedding_provider()
        assert len(created) == 1 and created[0].queries == ["warm-up"]
    finally:
        provider.get_embedding_provider.cache_clear()


# ------------------------------------------------ MODULE_SPEC scope (server-side)
def test_module_spec_chunks_are_excluded_by_default_and_reachable_when_requested() -> None:
    assert _ids(_repo(), exclude_document_types=["MODULE_SPEC"]) == {"reg"}
    assert _ids(_repo(), document_types=["MODULE_SPEC"]) == {"spec580"}
    # the program/regulation scope is untouched either way (never ELCE/AUTO/CISE specs)
    assert RetrievalFilters(exclude_document_types=["MODULE_SPEC"]).exclude_document_types == ["MODULE_SPEC"]


def test_search_tool_excludes_module_specs_unless_the_model_asks_for_them(tmp_path) -> None:
    from app.tools.context import ToolExecutionContext
    from app.tools.rag import SearchOfficialDocumentsTool

    rag = RecordingRAGService()
    tool = SearchOfficialDocumentsTool(_student_repository(tmp_path), rag)
    context = ToolExecutionContext(student_id="student-001")
    tool.execute({"query": "graduation requirements"}, context)
    tool.execute({"query": "graduation requirements", "document_types": ["REGULATION"]}, context)
    tool.execute({"query": "course content", "document_types": ["MODULE_SPEC"]}, context)
    default, regulation, spec = rag.requests
    assert default.exclude_document_types == ["MODULE_SPEC"] and default.document_types is None
    assert regulation.exclude_document_types is None and regulation.document_types == ["REGULATION"]
    assert spec.exclude_document_types is None and spec.document_types == ["MODULE_SPEC"]
    for request in (default, regulation, spec):
        assert (request.regulation, request.program) == (2023, "CAIE")
        assert request.top_k == get_settings().rag_candidate_top_k == 8


def test_the_model_cannot_set_the_exclusion_itself() -> None:
    from app.tools.rag import SearchOfficialDocumentsArguments

    with pytest.raises(ValueError):
        SearchOfficialDocumentsArguments(query="x", exclude_document_types=[])  # type: ignore[call-arg]


# ------------------------------------------------------------- garbled Arabic
def test_real_page_32_arabic_is_garbled_and_dropped() -> None:
    assert is_garbled_arabic(P32_ARABIC) is True
    assert clean_evidence_excerpt(P32_ARABIC) is None


def test_clean_arabic_is_kept() -> None:
    assert is_garbled_arabic(CLEAN_MSA) is False and is_garbled_arabic(CLEAN_EG) is False
    assert clean_evidence_excerpt(CLEAN_MSA) == CLEAN_MSA
    assert clean_evidence_excerpt(CLEAN_EG) == CLEAN_EG


def test_garbled_arabic_is_stripped_but_the_clean_english_clause_survives() -> None:
    excerpt = clean_evidence_excerpt(BYLAW_P32)
    assert excerpt is not None and excerpt.startswith("Article (23): Degree Awarding Requirements")
    assert not any("\u0600" <= ch <= "\u06ff" for ch in excerpt)


# ----------------------------------------------------------------- duplicates
def test_brief_p13_and_bylaw_p32_article_23_collapse_to_one_excerpt_with_two_citations() -> None:
    brief = _evidence(BRIEF_P13, "SRC-BYLAW_2023_BRIEF_ICHEP_PDF", 13, "Brief_ICHEP_.pdf", "c-brief")
    bylaw = _evidence(BYLAW_P32, "SRC-BYLAW_2023_PDF", 32, "Bylaw 2023.pdf", "c-bylaw")
    selected = select_document_excerpts([brief, bylaw])
    assert len(selected) == 1 and selected[0].evidence is brief and selected[0].also == (bylaw,)

    facts = AdvisorAcademicFacts(
        official_documents=[
            AdvisorOfficialDocumentFacts(
                call_id="d1", results=[brief, bylaw], evidence_available=True, coverage_status="AVAILABLE"
            )
        ]
    )
    rendered = render_advisor_response(facts, question="What are the degree awarding requirements?")
    bullets = [l for l in rendered.text.splitlines() if "•" in l]
    assert len(bullets) == 1 and "Brief ICHEP, page 13 (also Bylaw 2023, page 32)" in bullets[0]
    assert sorted((c.source_id, c.page) for c in rendered.verdicts[0].citations) == [
        ("SRC-BYLAW_2023_BRIEF_ICHEP_PDF", 13),
        ("SRC-BYLAW_2023_PDF", 32),
    ]


# ------------------------------------------------------- summary validator
EXCERPTS = [
    "To obtain the degree the student must pass at least 70% of the total credit hours of the program "
    "to register for the graduation project, with a GPA of at least 2.0 (Article 23, CSE492).",
    "Field training must be performed according to the bylaw rules.",
]
GOOD_EG = {
    "sentences": [
        {"text": "لازم الطالب ينجح في 70% على الأقل من الساعات المعتمدة للبرنامج عشان يسجل مشروع التخرج CSE492.", "cites": [1]},
        {"text": "ولازم يكون معدل التخرج 2.0 على الأقل، والتدريب الميداني بيتعمل حسب قواعد اللائحة.", "cites": [1, 2]},
    ],
    "insufficient": False,
}


def _summary(payload: Any, register: str = "EGYPTIAN_ARABIC"):
    raw = payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False)
    return parse_and_validate_summary(raw, EXCERPTS, register)


def test_a_good_egyptian_summary_is_accepted_with_markers() -> None:
    summary = _summary(GOOD_EG)
    assert summary.rendered_sentences()[0].endswith("CSE492. [1]")
    assert summary.rendered_sentences()[1].endswith("[1][2]")


def _with(index: int, **changes: Any) -> dict[str, Any]:
    payload = json.loads(json.dumps(GOOD_EG, ensure_ascii=False))
    payload["sentences"][index].update(changes)
    return payload


@pytest.mark.parametrize(
    ("payload", "register", "reason"),
    [
        (_with(0, cites=[]), "EGYPTIAN_ARABIC", "SUMMARY_MISSING_CITE"),
        (_with(0, cites=[3]), "EGYPTIAN_ARABIC", "SUMMARY_INVALID_CITE"),
        (_with(0, text="لازم الطالب ينجح في 80% من الساعات المعتمدة للبرنامج."), "EGYPTIAN_ARABIC", "SUMMARY_UNGROUNDED_NUMBER"),
        (_with(0, text="لازم الطالب يسجل CSE999 الأول."), "EGYPTIAN_ARABIC", "SUMMARY_UNGROUNDED_NUMBER"),
        (_with(0, text="كده انت هتتخرج الترم ده لو خلصت المواد."), "EGYPTIAN_ARABIC", "SUMMARY_VERDICT_LANGUAGE"),
        (_with(0, text="انت مؤهل للتخرج حسب المادة 23."), "EGYPTIAN_ARABIC", "SUMMARY_VERDICT_LANGUAGE"),
        (_with(0, text="You are eligible to graduate under Article 23."), "ENGLISH", "SUMMARY_VERDICT_LANGUAGE"),
        (GOOD_EG, "ARABIC", "SUMMARY_TONE_LINT_FAILED"),  # Egyptian wording in an MSA register
        (_with(0, text="The student must pass 70% of credit hours."), "EGYPTIAN_ARABIC", "SUMMARY_TONE_LINT_FAILED"),
        ("not json at all", "EGYPTIAN_ARABIC", "SUMMARY_NOT_JSON"),
        ("", "EGYPTIAN_ARABIC", "SUMMARY_EMPTY"),
        ({"sentences": GOOD_EG["sentences"]}, "EGYPTIAN_ARABIC", "SUMMARY_SCHEMA_INVALID"),
        ({"sentences": [], "insufficient": False}, "EGYPTIAN_ARABIC", "SUMMARY_LENGTH"),
        (_with(0, text="لازم " * 80 + "70%"), "EGYPTIAN_ARABIC", "SUMMARY_LENGTH"),
    ],
)
def test_summary_checks_fail_closed(payload: Any, register: str, reason: str) -> None:
    with pytest.raises(SummaryFailure) as caught:
        _summary(payload, register)
    assert caught.value.reason == reason


def test_one_sentence_is_enough_for_a_short_answer() -> None:
    assert len(_summary({"sentences": GOOD_EG["sentences"][:1], "insufficient": False}).sentences) == 1


def test_arabic_indic_digits_are_normalized_before_comparing_numbers() -> None:
    payload = _with(0, text="لازم الطالب ينجح في ٧٠% على الأقل من الساعات المعتمدة للبرنامج.")
    assert _summary(payload).sentences[0].cites == (1,)


def test_insufficient_is_accepted_without_sentences() -> None:
    assert _summary({"sentences": [], "insufficient": True}).insufficient is True


# ------------------------------------------------------------ orchestrator modes
class _DocTool(AcademicTool[SearchArguments]):
    name = "search_official_documents"
    description = "Search official academic documents for evidence."
    arguments_model = SearchArguments

    def _execute(self, arguments: SearchArguments, trusted_context: Any) -> dict[str, Any]:
        return {
            "results": [
                {
                    "text": EXCERPTS[0],
                    "source_id": "SRC-BYLAW_2023_PDF",
                    "file_name": "Bylaw 2023.pdf",
                    "page_start": 32,
                    "chunk_id": "c1",
                },
                {
                    "text": EXCERPTS[1] + " It is a graduation requirement of the program.",
                    "source_id": "SRC-BYLAW_2023_PDF",
                    "file_name": "Bylaw 2023.pdf",
                    "page_start": 40,
                    "chunk_id": "c2",
                },
            ],
            "citations": [{"source_id": "SRC-BYLAW_2023_PDF", "page": 32}],
            "requires_human_review": False,
        }


class _ScriptedProvider(QueueProvider):
    def generate(self, request):  # type: ignore[no-untyped-def]
        self.requests.append(request)
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


# Not a known bylaw topic, so both excerpts are shown and summarized.
QUESTION = "قولي إيه شروط المواد الاختيارية؟"
SUMMARY_JSON = json.dumps(GOOD_EG, ensure_ascii=False)


def _run(mode: str, second: GenerationResponse | Exception) -> tuple[Any, _ScriptedProvider]:
    script: list[Any] = [
        GenerationResponse(tool_calls=[_tool_call("search_official_documents", {"query": "graduation"})]),
        second,
    ]
    if mode == "shadow":
        # shadow keeps the legacy free-text round, then summarizes on the side
        script = [script[0], GenerationResponse(content="free prose"), second]
    provider = _ScriptedProvider(script)
    registry = ToolRegistry([RecordingEligibilityTool(), RecordingAuditTool(), _DocTool()])
    orchestrator = AdvisorOrchestrator(
        LLMService(provider), registry, rag_summary_policy=RagSummaryPolicy(mode)  # type: ignore[arg-type]
    )
    return orchestrator.respond(_request(QUESTION)), provider


def test_mode_off_keeps_the_legacy_free_text_flow() -> None:
    response, provider = _run("off", GenerationResponse(content="free prose"))
    assert response.rag_summary is None and len(provider.requests) == 2
    assert "•" in response.text and "[1]" not in response.text


def test_mode_shadow_reports_the_summary_but_serves_the_excerpts() -> None:
    response, _ = _run("shadow", GenerationResponse(content=SUMMARY_JSON))
    assert response.rag_summary.status == "SHADOW_VALID"
    assert "[1]" not in response.text and "•" in response.text
    assert response.grounding.status == "GROUNDED"


def test_mode_on_serves_the_validated_summary_then_numbered_excerpts() -> None:
    response, provider = _run("on", GenerationResponse(content=SUMMARY_JSON))
    assert response.rag_summary.status == "SERVED"
    lines = response.text.splitlines()
    assert "[1]" in lines[3] and lines[-3].strip().startswith("• [1]") and lines[-2].strip().startswith("• [2]")
    assert "اتأكد من مرشدك" in lines[-1]
    assert response.grounding.status == "GROUNDED" and len(provider.requests) == 2


@pytest.mark.parametrize(
    ("second", "reason"),
    [
        (GenerationResponse(content="not json"), "SUMMARY_NOT_JSON"),
        (GenerationResponse(content=json.dumps(_with(0, text="لازم الطالب ينجح في 99% من الساعات."), ensure_ascii=False)), "SUMMARY_UNGROUNDED_NUMBER"),
        (ProviderTimeoutError(), "PROVIDER_TIMEOUT"),
        (RuntimeError("boom"), "PROVIDER_ERROR"),
    ],
)
def test_mode_on_falls_back_to_the_excerpts_and_records_why(second, reason: str) -> None:
    response, _ = _run("on", second)
    assert response.rag_summary.status == "FALLBACK" and response.rag_summary.fallback_reason == reason
    assert "[1]" not in response.text and "•" in response.text
    assert response.grounding.status == "GROUNDED"


def test_insufficient_summary_serves_a_fixed_line_plus_the_excerpts() -> None:
    response, _ = _run("on", GenerationResponse(content='{"sentences": [], "insufficient": true}'))
    assert response.rag_summary.status == "SERVED"
    assert "مش بتجاوب على ده بوضوح" in response.text and "•" in response.text


def test_grounding_is_deterministic_regardless_of_the_models_free_prose() -> None:
    statuses = {
        _run("off", GenerationResponse(content=prose))[0].grounding.status
        for prose in ("You are eligible to graduate, see page 7 of SRC-OTHER.", "ok", "Article 23 is on page 32.")
    }
    assert statuses == {"GROUNDED"}


@pytest.mark.parametrize(
    ("register", "sentences"),
    [
        (
            "ENGLISH",
            ["The student must pass at least 70% of the credit hours to register for the graduation project.",
             "A graduation GPA of at least 2.0 is required by Article 23."],
        ),
        (
            "ARABIC",
            ["يجب أن يجتاز الطالب 70% على الأقل من الساعات المعتمدة للتسجيل في مشروع التخرج.",
             "ويشترط ألا يقل معدل التخرج عن 2.0 وفق المادة 23."],
        ),
    ],
)
def test_english_and_msa_summaries_are_accepted(register: str, sentences: list[str]) -> None:
    payload = {"sentences": [{"text": t, "cites": [1]} for t in sentences], "insufficient": False}
    assert len(_summary(payload, register).sentences) == 2


# =================================================================== Task C
from app.orchestration.composer import MOVE_POOLS, compose_from_plan_text, prepare_composition  # noqa: E402
from app.orchestration.doc_summary import SummarySentence, ValidatedSummary  # noqa: E402
from app.orchestration.orchestrator import AdvisorOrchestrationLimits  # noqa: E402
from tests.orchestration.f3_fixtures import QUESTIONS as F3_QUESTIONS, audit, elig, facts_for, plan_json  # noqa: E402

LATIN_EXCERPTS = [
    "To apply, open IMS and choose Available Trainings, then press +Request Training to apply for the 2 trainings.",
    "The Portal lists every offered training for the current term.",
]


def _latin(sentence: str, cites: list[int], register: str = "EGYPTIAN_ARABIC"):
    payload = {
        "sentences": [
            {"text": sentence, "cites": cites},
            {"text": "وكده بتقدم على التدريب.", "cites": [1]},
        ],
        "insufficient": False,
    }
    return parse_and_validate_summary(json.dumps(payload, ensure_ascii=False), LATIN_EXCERPTS, register)


def test_grounded_latin_and_quoted_ui_labels_are_accepted_in_egyptian_summaries() -> None:
    summary = _latin('افتح IMS واختار "Available Trainings" وبعدين اضغط على "+Request Training" للتقديم على 2 تدريب.', [1])
    assert summary.sentences[0].cites == (1,)


@pytest.mark.parametrize(
    "sentence",
    [
        "افتح الـ Dashboard واختار التدريب.",  # Latin not in any cited excerpt
        'افتح IMS واختار "Open Trainings".',  # quoted label not verbatim in the excerpt
        "افتح Portal واختار التدريب.",  # present only in an UNCITED excerpt
        "افتح IMS IMS IMS IMS IMS IMS IMS واختار التدريب.",  # more than 6 Latin tokens
    ],
)
def test_ungrounded_latin_is_rejected(sentence: str) -> None:
    with pytest.raises(SummaryFailure) as caught:
        _latin(sentence, [1])
    assert caught.value.reason == "SUMMARY_TONE_LINT_FAILED"


def test_a_token_in_a_cited_excerpt_is_accepted_but_not_when_only_the_other_is_cited() -> None:
    assert _latin("افتح Portal واختار التدريب.", [1, 2])
    with pytest.raises(SummaryFailure):
        _latin("افتح Portal واختار التدريب.", [1])


def test_cross_register_markers_are_still_enforced_and_global_lint_is_unchanged() -> None:
    from app.orchestration.composer import CompositionFailure, lint_tone

    with pytest.raises(SummaryFailure):
        _latin("ده بيتم من خلال IMS بس.", [1], register="ARABIC")  # Egyptian-only tokens in MSA
    with pytest.raises(CompositionFailure):
        lint_tone("افتح IMS للتقديم", "EGYPTIAN_ARABIC")  # the composer's lint stays strict


# ----------------------------------------------------------- excerpt hygiene
BRIEF_P3_TOC = (
    "Educa5on & Student Aﬀairs Sector\n3\n"
    "Article (19): Study Levels ........................................................................ 11\n"
    "Article (20): Semesters and Course Registration .............................................. 12\n"
    "Part IV: Study Regulations based on Credit Hour System ........................................... 13\n"
    "Article (21): Duration of Study ......................................................................... 13\n"
)


def test_table_of_contents_chunks_are_dropped_and_stray_toc_lines_removed() -> None:
    assert clean_evidence_excerpt(BRIEF_P3_TOC) is None
    mixed = "\n".join(
        [CLEAN_EN, CLEAN_EN.replace("fails", "withdraws"), CLEAN_EN.replace("repeat", "retake"),
         CLEAN_EN.replace("council", "dean"), "Part IV: Study Regulations ................................. 20"]
    )
    cleaned = clean_evidence_excerpt(mixed, max_chars=2000)
    assert cleaned is not None and "Part IV" not in cleaned and "withdraws" in cleaned


CLEAN_EN = "A student who fails a course must repeat it in the next regular semester unless excused by the council."


def _three_result_facts() -> AdvisorAcademicFacts:
    texts = [
        "The graduation project requires passing at least seventy percent of the total credit hours of the program.",
        "Field training must be completed according to the rules stipulated in these bylaws before graduation.",
        "Courses taken at another university need prior approval from the faculty council before transfer.",
    ]
    results = [
        _evidence(t, "SRC-BYLAW_2023_PDF", 10 + i, "Bylaw 2023.pdf", f"c{i}") for i, t in enumerate(texts)
    ]
    return AdvisorAcademicFacts(
        official_documents=[
            AdvisorOfficialDocumentFacts(call_id="d1", results=results, evidence_available=True, coverage_status="AVAILABLE")
        ]
    )


def test_a_served_summary_lists_only_the_cited_excerpts_with_original_numbers() -> None:
    summary = ValidatedSummary(
        sentences=(SummarySentence("Seventy percent is required.", (1,)), SummarySentence("Transfers need approval.", (3,)))
    )
    rendered = render_advisor_response(_three_result_facts(), question="What are the graduation rules?", document_summary=summary)
    bullets = [l.strip() for l in rendered.text.splitlines() if "•" in l]
    assert [b.split()[1] for b in bullets] == ["[1]", "[3]"]
    assert sorted(c.page for c in rendered.verdicts[0].citations) == [10, 12]
    assert "Field training" not in rendered.text  # uncited excerpt not shown


def test_fallback_and_insufficient_keep_up_to_three_excerpts() -> None:
    plain = render_advisor_response(_three_result_facts(), question="What are the graduation rules?")
    assert plain.text.count("•") == 3 and len(plain.verdicts[0].citations) == 3
    insufficient = render_advisor_response(
        _three_result_facts(), question="What are the graduation rules?",
        document_summary=ValidatedSummary(sentences=(), insufficient=True),
    )
    assert insufficient.text.count("•") == 3


# ------------------------------------------------------------------- polish
def test_the_more_offer_is_dropped_when_a_follow_up_question_is_emitted() -> None:
    facts = facts_for(elig("INELIGIBLE", review=False))
    register = "ENGLISH"
    inputs = prepare_composition(facts, register, F3_QUESTIONS[register])
    more = next(v for v in MOVE_POOLS[register]["NEXT_STEP"] if v.gate == "more")
    base = json.loads(plan_json(inputs, variant=0, follow_up="OFFER_AUDIT"))
    base["blocks"].append({"move": "NEXT_STEP", "variant": more.variant_id})
    with_follow_up = compose_from_plan_text(json.dumps(base), inputs, facts)
    assert more.text not in with_follow_up.text
    assert any(span.kind == "follow_up" for span in with_follow_up.spans)
    del base["follow_up"]
    without = compose_from_plan_text(json.dumps(base), inputs, facts)
    assert more.text in without.text


@pytest.mark.parametrize(
    ("register", "with_registration", "without_registration"),
    [
        ("ENGLISH", "please confirm with your academic advisor before registering.", "please confirm with your academic advisor."),
        ("ARABIC", "يُرجى التأكد من المرشد الأكاديمي قبل التسجيل.", "يُرجى التأكد من المرشد الأكاديمي."),
        ("EGYPTIAN_ARABIC", "ياريت تأكد مع مرشدك الأكاديمي قبل التسجيل.", "ياريت تأكد مع مرشدك الأكاديمي."),
    ],
)
def test_before_registering_only_when_an_eligibility_or_basket_fact_is_present(
    register: str, with_registration: str, without_registration: str
) -> None:
    from app.orchestration.composer import build_footer_lines

    audit_fact = audit().model_copy(update={"requires_human_review": True})
    audit_only = " ".join(build_footer_lines(facts_for(audit_fact), register))
    assert audit_only.endswith(without_registration) and with_registration not in audit_only
    eligibility = " ".join(build_footer_lines(facts_for(elig("INELIGIBLE", review=True)), register))
    assert eligibility.endswith(with_registration)


# ------------------------------------------------- shadow / on call sequences
def _doc_then_eligibility_script(second_round: list[Any]) -> list[Any]:
    return [
        GenerationResponse(tool_calls=[_tool_call("search_official_documents", {"query": "graduation"})]),
        *second_round,
    ]


def _provider_run(mode: str, script: list[Any], limits: AdvisorOrchestrationLimits | None = None):
    provider = _ScriptedProvider(script)
    registry = ToolRegistry([RecordingEligibilityTool(), RecordingAuditTool(), _DocTool()])
    orchestrator = AdvisorOrchestrator(
        LLMService(provider), registry, limits=limits, rag_summary_policy=RagSummaryPolicy(mode)  # type: ignore[arg-type]
    )
    return orchestrator.respond(_request(QUESTION)), provider


def _shape(provider: _ScriptedProvider) -> list[tuple[int, int, str]]:
    return [(len(r.messages), len(r.tools), r.messages[-1].content[:40]) for r in provider.requests]


def test_shadow_keeps_the_exact_call_sequence_for_a_search_then_eligibility_turn() -> None:
    elig_call = GenerationResponse(tool_calls=[_tool_call("check_course_eligibility", {"course_code": "CSE341"}, "call-2")])
    final = GenerationResponse(content="All done.")
    off, off_provider = _provider_run("off", _doc_then_eligibility_script([elig_call, final]))
    shadow, shadow_provider = _provider_run("shadow", _doc_then_eligibility_script([elig_call, final]))
    assert _shape(shadow_provider) == _shape(off_provider) and len(off_provider.requests) == 3
    assert shadow.text == off.text and shadow.rag_summary is None


def test_shadow_on_a_document_only_turn_adds_only_a_trailing_side_call() -> None:
    off, off_provider = _provider_run("off", _doc_then_eligibility_script([GenerationResponse(content="free prose")]))
    shadow, shadow_provider = _provider_run(
        "shadow",
        _doc_then_eligibility_script([GenerationResponse(content="free prose"), GenerationResponse(content=SUMMARY_JSON)]),
    )
    assert _shape(shadow_provider)[:2] == _shape(off_provider)
    assert len(shadow_provider.requests) == 3 and shadow_provider.requests[2].tools == []
    assert shadow.text == off.text and shadow.rag_summary.status == "SHADOW_VALID"


NEEDS_MORE = GenerationResponse(content='{"sentences": [], "insufficient": false, "needs_more_tools": true}')


def test_on_mode_allows_one_more_tool_round_when_the_summary_needs_another_tool() -> None:
    elig_call = GenerationResponse(tool_calls=[_tool_call("check_course_eligibility", {"course_code": "CSE341"}, "call-2")])
    response, provider = _provider_run(
        "on", _doc_then_eligibility_script([NEEDS_MORE, elig_call, GenerationResponse(content="final")])
    )
    assert [e.tool_name for e in response.tool_executions] == ["search_official_documents", "check_course_eligibility"]
    assert len(provider.requests) == 4 and provider.requests[2].tools  # tool selection resumed
    assert response.rag_summary.fallback_reason == "NEEDS_MORE_TOOLS_ROUND"


def test_on_mode_falls_back_to_the_excerpts_when_the_tool_budget_is_exhausted() -> None:
    response, provider = _provider_run(
        "on", _doc_then_eligibility_script([NEEDS_MORE]), limits=AdvisorOrchestrationLimits(max_tool_rounds=1)
    )
    assert response.rag_summary.status == "FALLBACK"
    assert response.rag_summary.fallback_reason == "NEEDS_MORE_TOOLS_BUDGET_EXHAUSTED"
    assert "•" in response.text and len(provider.requests) == 2


def test_on_mode_falls_back_when_the_model_calls_no_new_tool_after_the_bounce() -> None:
    response, _ = _provider_run(
        "on", _doc_then_eligibility_script([NEEDS_MORE, GenerationResponse(content="no tool")])
    )
    assert response.rag_summary.fallback_reason == "NEEDS_MORE_TOOLS_NO_NEW_TOOL" and "•" in response.text


def test_document_summary_defaults_to_on_and_response_mode_default_is_unchanged(monkeypatch) -> None:
    from app.core.config import Settings

    for name in ("ADVISOR_RAG_SUMMARY", "ADVISOR_RESPONSE_MODE"):
        monkeypatch.delenv(name, raising=False)
    settings = Settings(_env_file=None)
    assert settings.advisor_rag_summary == "on"
    assert settings.advisor_response_mode == "template"
