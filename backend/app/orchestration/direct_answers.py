"""Answers the backend gives by itself, before any model call.

Two kinds of message must not depend on a language model:

* a student who may be in distress: they get a fixed, kind reply with the national
  mental health hotline, even when the model is down;
* "how many hours can I register?": the number comes from the load rule in the
  bylaw and the GPA in the student's own record.
"""

from __future__ import annotations

import logging
import re
import unicodedata
from collections.abc import Callable
from typing import Any, Literal

from app.orchestration.contracts import AdvisorResponse
from app.orchestration.facts import AdvisorGroundingAssessment
from app.orchestration.verdicts import (
    ResponseLanguage,
    ar_courses,
    ar_credit_hours,
    detect_response_language,
)
from app.planning.domain.semester import LoadBand, TermType

logger = logging.getLogger(__name__)

Distress = Literal["CRISIS", "OTHER", "STRAIN"]

# Ministry of Health and Population mental health line, free psychological support
# around the clock (checked 2026-12-23), and the ambulance.
SUPPORT_HOTLINE = "16328"
AMBULANCE = "123"

_DIACRITICS = re.compile("[\u064b-\u065f\u0670\u0640]")
_COURSE_CODE = re.compile(r"\b[a-z]{3}(?:\d{3}|x\d{2})\b")


def _norm(text: str) -> str:
    text = _DIACRITICS.sub("", unicodedata.normalize("NFKC", text)).casefold()
    text = re.sub("[أإآ]", "ا", text).replace("ى", "ي").replace("ة", "ه")
    text = re.sub(r"[’‘`']", "", text)  # don't, dont and don’t read the same
    return " ".join(re.sub(r"[^\w\s]", " ", text).split())


def _any(*patterns: str) -> re.Pattern[str]:
    return re.compile("|".join(rf"(?<!\w)(?:{p})(?!\w)" for p in patterns))


_NO_WANT_AR = r"(?:مش|مو|ما) (?:عايز|عايزه|عاوز|عاوزه|حابب|حابه)"
_WANT_AR = r"(?:عايز|عايزه|عاوز|عاوزه|نفسي|ياريت|يا ريت|بتمني|اتمني)"
_THINK_AR = r"(?:بفكر|هفكر|فكرت|افكر|بفكر في اني|ناوي|ناويه|هحاول|حاولت)"

_CRISIS = _any(
    r"kill(?:ing)? my ?self",
    r"(?:commit|committing|think about|thinking about|thinking of|consider|considering|attempt|attempted) suicide",
    r"(?:i am|im|i feel|feeling|been) suicidal",
    r"suicidal thoughts",
    r"(?:end|ending|take|taking) my (?:own )?life",
    r"end it all",
    r"(?:want|wanna|wish|going|ready) (?:to |i could )?die(?! (?:of|from) )",
    r"wish i (?:was|were) (?:dead|never born)",
    r"better off dead",
    r"(?:dont|do not|no longer) (?:want to|wanna) (?:live|be alive|be here|exist|wake up)(?! (?:in|with|at|on|near) )",
    r"no reason to live|(?:life|living) (?:is not|isnt|is no longer) worth (?:it|living)",
    r"(?:مليش|ماليش) (?:نفس|رغبه) (?:اني )?اعيش",
    r"(?:hurt|hurting|harm|harming|cut|cutting) my ?self",
    r"self ?harm",
    r"(?:ا|ه|ح|ب)?نتحر",
    rf"(?:{_WANT_AR}|{_THINK_AR}) (?:ف |في )?ال?انتحار",
    r"افكار انتحاريه",
    rf"(?:{_WANT_AR}|{_THINK_AR}) (?:ا?موت|اموت) نفسي",
    r"(?:هموت|حموت|اموت|بموت|اقتل|هقتل|حقتل) نفسي",
    rf"{_WANT_AR} (?:اني )?اموت(?! في| من| علي)",
    rf"(?:{_WANT_AR}|{_THINK_AR}|{_THINK_AR} اني) (?:اءذي|ااذي|اذي|اؤذي|اجرح|اعور) نفسي",
    r"ب(?:اذي|ااذي|ؤذي|عور|جرح) نفسي",
    rf"{_NO_WANT_AR} (?:اعيش|ابقي عايشه?|اكون عايشه?|اصحي تاني)(?! في| مع| عند| بره| هنا| لوحدي)",
    r"(?:انهي|هنهي|اخلص من) حياتي",
    r"(?:مفيش|مافيش|ملهاش|مالهاش) (?:فايده|معني|لازمه|قيمه) (?:من |ل|في )?(?:حياتي|وجودي)",
    r"(?:حياتي|وجودي) (?:مالهاش|ملهاش|مالوش|ملوش|مفيهاش|مفيش فيها|بلا) (?:فايده|معني|لازمه|قيمه)",
    r"my life (?:is|has) (?:pointless|meaningless|worthless|over|no point|no meaning)",
    r"مفيش (?:سبب|لازمه|داعي) (?:اني )?اعيش",
    r"(?:3ayez|3ayz|3ayza|3awez|3awz|3awza|nefsy|nefsi) (?:a|2a)moo?t(?! f)",
    r"(?:mesh|msh|mish) (?:3ayez|3ayz|3ayza|3awez|3awz|3awza) (?:a|2a)3ee?i?sh(?! f)",
    r"(?:h|ha|a|2a)?nta(?:7|h)er",
    r"(?:h|ha|a|2a)(?:2tel|qtel|mawet|mwt) nafs[iy]",
)
# Someone the student is worried about.
_WHO = r"(?:friend|roommate|colleague|classmate|brother|sister|cousin|girlfriend|boyfriend|someone|he|she|they)"
_OTHER_PERSON = _any(
    rf"{_WHO} (?:\w+ ){{0,4}}(?:suicidal|suicide|(?:kill|hurt|harm|cut)(?:ing|ting)? (?:him|her|them)sel(?:f|ves)|(?:wants?|wanna) (?:to )?die)",
    r"(?:عايزه?|عاوزه?|بيفكر|بتفكر|هيحاول|هتحاول|حاول|حاولت) (?:انه |انها )?(?:ي|ت)(?:نتحر|موت نفسه|موت نفسها|اذي نفسه|اذي نفسها)",
    r"(?:بيفكر|بتفكر) (?:ف |في )?ال?انتحار",
)
# A question such as "is taking 21 hours suicide?" is a figure of speech.
_STRAIN = _any(
    r"(?:i am|im|i feel|feeling|been) (?:so |very |really |completely |too )*(?:depressed|hopeless|worthless|broken|empty inside)",
    r"(?:cant|cannot|can not) (?:go on|take it|do this|cope)(?: any ?more| any longer)",
    r"(?:cant|cannot|can not) go on(?! (?:the|a|an|my|any|to|with) )",
    r"(?:having|had) (?:a |an )?(?:panic attacks?|mental breakdown|nervous breakdown|breakdown)",
    r"(?:hate|hating) (?:my life|my ?self)",
    r"مكتئبه?|عندي اكتئاب|جالي اكتئاب|دخلت في اكتئاب",
    r"(?:انا |حاسس اني |حاسه اني )?(?:مخنوقه?) (?:اوي|جدا|قوي|ومش|و مش|من كل حاجه|من الدنيا|من حياتي)",
    r"(?:انا )(?:مخنوقه?|منهاره?)",
    r"(?:تعبت|تعبانه?|مدمره?|منهاره?) نفسيا",
    r"مش قادره? (?:اكمل|استحمل)(?! (?:في )?(?:الماده|الكورس|المشروع|المقرر|التسجيل|الترم))",
    r"(?:حاسس|حاسه) (?:اني |باني )?(?:فاشله?|ماليش لازمه|مليش لازمه|ضايعه?)",
    r"(?:بكره|كرهت|كاره|كارهه|تعبت من|زهقت من) (?:نفسي|حياتي)",
    r"(?:ana )?ma5noo?[2q]a? (?:awy|awi|gedan|w)",
    r"te3ebt nafs[iy]yan|ta3ban nafs[iy]yan",
)


def detect_distress(message: str) -> Distress | None:
    """``CRISIS`` for words about dying or self-harm, ``STRAIN`` for heavy distress,
    ``OTHER`` when the student is worried about someone else."""

    text = _norm(message)
    if _CRISIS.search(text):
        return "CRISIS"
    if _OTHER_PERSON.search(text):
        return "OTHER"
    if _STRAIN.search(text):
        return "STRAIN"
    return None


def names_course_code(message: str) -> bool:
    return bool(_COURSE_CODE.search(_norm(message)))


def _pick(language: ResponseLanguage, en: str, ar: str, eg: str) -> str:
    if language is ResponseLanguage.EGYPTIAN_ARABIC:
        return eg
    if language is ResponseLanguage.ARABIC:
        return ar
    if language is ResponseLanguage.MIXED:
        return f"{en}\n{eg}"
    return en


def support_text(level: Distress, message: str) -> str:
    language = detect_response_language(message)
    if level == "CRISIS":
        return _pick(
            language,
            "I'm really sorry you're feeling this much pain. Thank you for saying it. You matter far more than any course or grade.\n"
            f"Please talk to someone right now: the mental health hotline {SUPPORT_HOTLINE} answers day and night. "
            f"If you might hurt yourself or you are in danger, call an ambulance on {AMBULANCE} or go to the nearest hospital.\n"
            "If you can, don't stay alone: call a friend or someone in your family you trust and tell them what you told me.\n"
            "I'm an academic assistant, so I can't give you the support a person can. If I misunderstood you, just tell me what you meant.",
            "يؤسفني حقًا أنك تمر بهذا الألم، وشكرًا لأنك تحدثت عنه. أنت أهم بكثير من أي مقرر أو درجة.\n"
            f"أرجوك تحدث مع شخص الآن: الخط الساخن للصحة النفسية {SUPPORT_HOTLINE} يعمل على مدار الساعة. "
            f"وإذا كنت قد تؤذي نفسك أو كنت في خطر، فاتصل بالإسعاف على {AMBULANCE} أو توجه إلى أقرب مستشفى.\n"
            "وإن استطعت فلا تبقَ وحدك: اتصل بصديق أو بشخص تثق به من أسرتك وأخبره بما قلته لي.\n"
            "أنا مساعد أكاديمي ولا أستطيع أن أقدم لك الدعم الذي يقدمه إنسان. وإذا كنت قد أسأت فهمك، فأخبرني بما تقصده.",
            "أنا آسف بجد إنك حاسس بالوجع ده، وكويس إنك قلته. إنت أهم بكتير من أي مادة أو درجة.\n"
            f"أرجوك كلّم حد دلوقتي: الخط الساخن للصحة النفسية {SUPPORT_HOTLINE} شغال 24 ساعة. "
            f"ولو ممكن تأذي نفسك أو في خطر، اتصل بالإسعاف {AMBULANCE} أو روح أقرب مستشفى.\n"
            "ولو تقدر متقعدش لوحدك: كلّم صاحبك أو حد من أهلك بتثق فيه وقوله اللي قلته لي.\n"
            "أنا مساعد أكاديمي ومش هقدر أقدم الدعم اللي بني آدم يقدر يقدمه. ولو فهمتك غلط، قولّي تقصد إيه.",
        )
    if level == "OTHER":
        return _pick(
            language,
            "Thank you for looking out for them. Take it seriously, and don't carry it alone.\n"
            f"The mental health hotline {SUPPORT_HOTLINE} answers day and night, for them and for you, and can tell you what to do. "
            f"If they are in danger right now, stay with them if it is safe and call an ambulance on {AMBULANCE}.\n"
            "Listen without judging, and tell someone they trust in their family.",
            "شكرًا لاهتمامك به. خذ الأمر بجدية ولا تتحمله وحدك.\n"
            f"الخط الساخن للصحة النفسية {SUPPORT_HOTLINE} يعمل على مدار الساعة، له ولك، ويرشدك إلى ما يمكن فعله. "
            f"وإذا كان في خطر الآن فابقَ معه إن كان ذلك آمنًا واتصل بالإسعاف على {AMBULANCE}.\n"
            "استمع إليه دون لوم، وأخبر شخصًا يثق به من أسرته.",
            "كويس إنك واخد بالك منه. خد الموضوع بجد، ومتشيلهوش لوحدك.\n"
            f"الخط الساخن للصحة النفسية {SUPPORT_HOTLINE} شغال 24 ساعة، ليه وليك، وهيقولولك تعمل إيه. "
            f"ولو هو في خطر دلوقتي، خليك معاه لو ده آمن واتصل بالإسعاف {AMBULANCE}.\n"
            "اسمعه من غير لوم، وقول لحد من أهله هو بيثق فيه.",
        )
    return _pick(
        language,
        "I'm sorry things feel this heavy. Many students go through this, and it doesn't mean you have failed.\n"
        f"Talking to someone helps: the mental health hotline {SUPPORT_HOTLINE} answers day and night, and a friend or someone in your family you trust can be there too.\n"
        "When it comes to your studies, your academic advisor can go through the options with you. If you want, tell me what worries you most, a course, your GPA or your plan, and we'll take it one step at a time.",
        "يؤسفني أن الأمور ثقيلة عليك إلى هذا الحد. كثير من الطلاب يمرون بهذا، وهو لا يعني أنك فشلت.\n"
        f"الحديث مع شخص يساعد: الخط الساخن للصحة النفسية {SUPPORT_HOTLINE} يعمل على مدار الساعة، ويمكنك أيضًا أن تتحدث مع صديق أو شخص تثق به من أسرتك.\n"
        "أما الدراسة، فمرشدك الأكاديمي يستطيع أن يراجع معك الخيارات. وإن أردت فأخبرني بأكثر ما يقلقك، مقرر أو معدلك أو خطتك، ونبدأ خطوة بخطوة.",
        "أنا آسف إن الدنيا تقيلة عليك كده. طلبة كتير بيعدّوا بده، ومش معناه إنك فشلت.\n"
        f"الكلام مع حد بيفرق: الخط الساخن للصحة النفسية {SUPPORT_HOTLINE} شغال 24 ساعة، وممكن كمان تكلم صاحبك أو حد من أهلك بتثق فيه.\n"
        "وبالنسبة للدراسة، مرشدك الأكاديمي يقدر يراجع معاك الاختيارات. ولو حابب، قولّي إيه أكتر حاجة قلقاك، مادة ولا الـ GPA ولا خطتك، ونمشيها خطوة خطوة.",
    )


# ------------------------------------------------------------ hour limit
_HOURS = _any(
    r"how many (?:credit |credits? |more )?(?:hours|credits)",
    r"(?:max|maximum|most|limit)(?: \w+){0,4} (?:hours|credits|load)",
    r"(?:credit )?(?:hours?|credit|load) limit",
    r"(?:الاقصي|اقصي)(?: \w+){0,3} (?:لل|ال)?ساعات",
    r"كام ساعه|عدد (?:ال)?ساعات|كام ساعات",
    r"(?:kam|cam) (?:sa3a|saa|credit)",
)
_REGISTER = _any(
    r"(?:can|could|may|allowed to|able to) (?:i |to )?(?:register|take|enroll?|get|do|have)(?: in| for)?",
    r"allowed|permitted|limit|(?:max|maximum)",
    r"(?:اقدر|يحق لي|مسموح|مسموحلي|ينفع|ممكن|يمكنني|استطيع|الحد الاقصي|اقصي)",
    r"(?:a2dar|ayenfa3|yenfa3|momken|a5er)",
)
_OTHER_HOURS = _any(
    r"left|remaining|remain|finish|graduate|graduation|completed|passed|so far|training|already",
    r"(?:فاضل|باقي|متبقي|اتخرج|تخرج|خلصت|تدريب|عديت)\w*",
    r"fadel\w*|at5arag|kh?alast",
)


# The student's own case. "What is the maximum load?" is about the rule, and the
# bylaw search answers it with its source.
_ABOUT_ME = _any(
    r"i|me|my",
    r"(?:اقدر|يحق لي|مسموح لي|مسموحلي|يمكنني|استطيع|ليا|عندي)",
    r"(?:اخد|اخذ|اسجل)\w*",
    r"(?:a2dar|asagel|a5od|akhod)",
)
# Another GPA than the one in the record.
_WHAT_IF = _any(r"if|suppose|gpa (?:of |is |was )?\d.*|student with|لو|اذا|law")


def asks_hour_limit(message: str) -> bool:
    """True when the whole question is how many hours this student may register."""

    text = _norm(message)
    return bool(
        _HOURS.search(text)
        and _REGISTER.search(text)
        and _ABOUT_ME.search(text)
        and not _WHAT_IF.search(text)
        and not _OTHER_HOURS.search(text)
        and not names_course_code(message)
    )


def _number(value: int | float) -> str:
    return f"{value:g}"


def _hour_limit_text(
    language: ResponseLanguage, gpa: float, main: LoadBand, summer: LoadBand | None
) -> str:
    def en(band: LoadBand) -> str:
        return f"{_number(band.max_credit_hours)} credit hours or {band.max_course_count} courses"

    def ar(band: LoadBand, egyptian: bool) -> str:
        hours = ar_credit_hours(band.max_credit_hours, egyptian=egyptian)
        return f"{hours} أو {ar_courses(band.max_course_count, egyptian=egyptian)}"

    g = _number(gpa)
    return _pick(
        language,
        f"With your cumulative GPA of {g}, you can register up to {en(main)} in a main term (Fall or Spring), whichever gives you more."
        + (f"\nIn the summer term the limit is {en(summer)}." if summer else "")
        + "\nYour advisor still has to approve your registration.",
        f"بمعدلك التراكمي {g}، يمكنك تسجيل {ar(main, False)} كحد أقصى في الفصل الأساسي (الخريف أو الربيع)، أيهما أكبر."
        + (f"\nوفي الفصل الصيفي الحد الأقصى {ar(summer, False)}." if summer else "")
        + "\nويبقى التسجيل بحاجة إلى موافقة مرشدك الأكاديمي.",
        f"بالـ GPA بتاعك ({g})، أقصى حاجة تقدر تسجلها في الترم الأساسي (الخريف أو الربيع) {ar(main, True)}، أيهما أكبر."
        + (f"\nوفي الترم الصيفي الحد {ar(summer, True)}." if summer else "")
        + "\nوالتسجيل لازم مرشدك الأكاديمي يوافق عليه.",
    )


def _hour_limit_unknown(language: ResponseLanguage) -> str:
    return _pick(
        language,
        "The limit depends on your cumulative GPA, and I don't have the GPA or the approved rule I need in your record, so I won't guess a number. Please ask your academic advisor.",
        "يعتمد الحد الأقصى على معدلك التراكمي (GPA)، ولا أجد في سجلك المعدل أو القاعدة المعتمدة التي أحتاجها، لذلك لن أخمن رقمًا. اسأل مرشدك الأكاديمي.",
        "الحد الأقصى بيعتمد على الـ GPA بتاعك، ومش لاقي في سجلك الـ GPA أو القاعدة المعتمدة اللي محتاجها، فمش هخمّن رقم. اسأل مرشدك الأكاديمي.",
    )


def _reply(text: str, *, review: bool = False) -> AdvisorResponse:
    # The text is fixed backend wording, never model prose.
    return AdvisorResponse(
        text=text,
        requires_human_review=review,
        grounding=AdvisorGroundingAssessment(status="GROUNDED"),
    )


def support_response(level: Distress, message: str) -> AdvisorResponse:
    return _reply(support_text(level, message))


def build_hour_limit_provider(
    *, student_repository: Any, load_policy: Any
) -> Callable[[str, str], AdvisorResponse | None]:
    """``(student_id, message) -> answer`` for the hour-limit question, else None."""

    def provide(student_id: str, message: str) -> AdvisorResponse | None:
        if not asks_hour_limit(message):
            return None
        language = detect_response_language(message)
        try:
            state = student_repository.get_student_state(student_id)
            if state is None:
                return None
            bands: dict[TermType, LoadBand | None] = {}
            for term in (TermType.MAIN, TermType.SUMMER):
                resolution = load_policy.resolve(
                    regulation=state.regulation, program=state.program, term_type=term
                )
                usable = resolution.available and state.gpa is not None
                bands[term] = resolution.policy.band_for(term, state.gpa) if usable else None
        except Exception:
            logger.warning("hour limit lookup unavailable", exc_info=True)
            return None
        main = bands[TermType.MAIN]
        if main is None:
            return _reply(_hour_limit_unknown(language), review=True)
        return _reply(_hour_limit_text(language, state.gpa, main, bands[TermType.SUMMER]))

    return provide


__all__ = [
    "AMBULANCE",
    "SUPPORT_HOTLINE",
    "asks_hour_limit",
    "build_hour_limit_provider",
    "detect_distress",
    "names_course_code",
    "support_response",
    "support_text",
]
