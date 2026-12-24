"""Answers the backend gives by itself, before any model call.

These must not depend on a language model:

* a student who may be in distress: they get a fixed, kind reply with the national
  mental health hotline, even when the model is down;
* "how many hours can I register?": the number comes from the load rule in the
  bylaw and the GPA in the student's own record;
* "what is my GPA?" and "am I on warning?": both are read from that record;
* several courses in one summer: their hours next to the summer limit.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from app.orchestration.bylaw_rules import (
    asks_training_weeks,
    claimed_gpa,
    hour_rule_lines,
    only_training_weeks,
    training_weeks_text,
)
from app.orchestration.contracts import AdvisorResponse
from app.orchestration.facts import AdvisorGroundingAssessment
from app.orchestration.fixed_replies import fixed_reply
from app.orchestration.text_match import any_phrase, normalize, pick
from app.orchestration.verdicts import (
    RenderedCitation,
    RenderedVerdict,
    RenderedVerdictKind,
    ResponseLanguage,
    ar_courses,
    ar_credit_hours,
    detect_response_language,
    named_course_codes,
)
from app.planning.domain.course import Regulation
from app.planning.domain.semester import LoadBand, TermType

logger = logging.getLogger(__name__)

Distress = Literal["CRISIS", "OTHER", "STRAIN"]
# ``student_id -> (WARNING | GOOD | None, {cumulative_gpa, threshold, term})``
StandingLookup = Callable[[str], tuple[str | None, dict[str, Any] | None]]

# Ministry of Health and Population mental health line, free psychological support
# around the clock (checked 2026-12-23), and the ambulance.
SUPPORT_HOTLINE = "16328"
AMBULANCE = "123"

# "cse221", "cse 221" and "asux11"; not "the 144 hours".
_COURSE_CODE = re.compile(
    r"\b[a-z]{3}(?:\d{3}|x\d{2})\b|\b(?!the|for|are|has|and|all|get|gpa|max|any|out)[a-z]{3} \d{3}\b"
)


_NO_WANT_AR = r"(?:مش|مو|ما) (?:عايز|عايزه|عاوز|عاوزه|حابب|حابه)"
_WANT_AR = r"(?:عايز|عايزه|عاوز|عاوزه|نفسي|ياريت|يا ريت|بتمني|اتمني)"
_THINK_AR = r"(?:بفكر|هفكر|فكرت|افكر|بفكر في اني|ناوي|ناويه|هحاول|حاولت)"

# "I could die of laughter" is not a wish to die; "from the pressure" can be.
_JOKE_EN = r"(?! (?:of|from) (?:laugh\w*|boredom|hunger|embarrassment|cringe|curiosity|excitement))"
_JOKE_AR = r"(?! من (?:كتر )?(?:ال)?(?:ضحك|جوع|زهق|ملل|حر|برد|كسوف|احراج|فرحه|حماس)| علي)"

_CRISIS = any_phrase(
    r"kill(?:ing)? my ?self",
    r"(?:commit|committing|think about|thinking about|thinking of|consider|considering|attempt|attempted) suicide",
    r"(?:i am|im|i feel|feeling|been) suicidal",
    r"suicidal thoughts",
    r"(?:end|ending|take|taking) my (?:own )?life",
    r"end it all",
    r"(?:want|wanna|wish|going|ready) (?:to |i could )?die" + _JOKE_EN,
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
    rf"{_WANT_AR} (?:اني )?اموت{_JOKE_AR}",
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
_OTHER_PERSON = any_phrase(
    rf"{_WHO} (?:\w+ ){{0,4}}(?:suicidal|suicide|(?:kill|hurt|harm|cut)(?:ing|ting)? (?:him|her|them)sel(?:f|ves)|(?:wants?|wanna) (?:to )?die)",
    r"(?:عايزه?|عاوزه?|بيفكر|بتفكر|هيحاول|هتحاول|حاول|حاولت) (?:انه |انها )?(?:ي|ت)(?:نتحر|موت نفسه|موت نفسها|اذي نفسه|اذي نفسها)",
    r"(?:بيفكر|بتفكر) (?:ف |في )?ال?انتحار",
)
# A question such as "is taking 21 hours suicide?" is a figure of speech.
_STRAIN = any_phrase(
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

    text = normalize(message)
    if _CRISIS.search(text):
        return "CRISIS"
    if _OTHER_PERSON.search(text):
        return "OTHER"
    if _STRAIN.search(text):
        return "STRAIN"
    return None


def names_course_code(message: str) -> bool:
    return bool(_COURSE_CODE.search(normalize(message)))


def support_text(level: Distress, message: str) -> str:
    language = detect_response_language(message)
    if level == "CRISIS":
        return pick(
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
        return pick(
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
    return pick(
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
HourLimitIntent = Literal["ONLY", "PART"]

_HOURS = any_phrase(
    r"how many (?:credit |credits? |more )?(?:hours|credits)",
    r"how many (?:courses|subjects|classes)",
    r"(?:max|maximum|most|limit)(?: \w+){0,4} (?:hours|credits|load|courses|subjects)",
    r"(?:credit )?(?:hours?|credit|load) limit",
    r"\d+ (?:credit )?(?:hours|credits)|\d+ ساع(?:ه|ات)",
    r"(?:الاقصي|اقصي)(?: \w+){0,3} (?:لل|ال)?(?:ساعات|حمل|مواد|عبء)",
    r"كام ساعه|عدد (?:ال)?(?:ساعات|مواد|مقررات)|كام ساعات",
    r"كام (?:ماده|مواد|مقرر|كورس)",
    r"(?:kam|cam) (?:sa3a|saa|credit|mada|madda|course)",
)
_REGISTER = any_phrase(
    r"(?:can|could|may|allowed to|able to) (?:i |to )?(?:register|take|enroll?|get|do|have)(?: in| for)?",
    r"(?:can|could|may) (?:an? |the )?students?(?: \w+){0,6} (?:register|take|enroll?)",
    r"allowed|permitted|limit|(?:max|maximum)",
    r"(?:اقدر|يحق لي|مسموح|مسموحلي|ينفع|ممكن|يمكنني|استطيع|الحد الاقصي|اقصي)",
    r"(?:a2dar|ayenfa3|yenfa3|momken|a5er)",
)
_OTHER_HOURS = any_phrase(
    r"left|remaining|remain|finish|graduate|graduation|completed|passed|so far|training|already",
    r"failed?|electives?",
    r"(?:فاضل|باقي|متبقي|اتخرج|تخرج|خلصت|تدريب|عديت|نجحت|سقطت)\w*",
    r"fadel\w*|at5arag|kh?alast",
)


# The student's own case. "What is the maximum load?" is about the rule, and the
# bylaw search answers it with its source.
_ABOUT_ME = any_phrase(
    r"i|me|my",
    r"(?:اقدر|يحق لي|مسموح لي|مسموحلي|يمكنني|استطيع|ليا|عندي)",
    r"(?:اخد|اخذ|اسجل)\w*",
    r"(?:a2dar|asagel|a5od|akhod)",
)
# The search answered the summer question with the limit of a main term, so this one
# always comes from the rule.
_SUMMER = any_phrase(r"summer", r"(?:ال|لل)?(?:صيف|صيفي|صيفيه)", r"(?:el ?)?(?:seif|sayf|saif)")
# Another GPA than the one in the record.
_WHAT_IF = any_phrase(r"if|suppose|gpa (?:of |is |was )?\d.*|student with|لو|اذا|law")
# Another subject next to the hours: the rest of the question still needs an answer.
_OTHER_TOPIC = any_phrase(
    r"progress|prerequisites?|eligible|left|remaining|graduat\w*|withdraw\w*|drop|retake|repeat|improve",
    r"training|standing|warning|probation|fees|attendance|absence|project|electives?|plan|gpa|transfer",
    r"(?:ال)?(?:تقدم|متطلب\w*|شروط|انسحاب|حذف|اعاده|تحسين|تدريب|انذار|مشروع|اختياري\w*|خطه|غياب|حضور|مصاريف)",
    r"تقدمي|خطتي|معدلي|(?:فاضل|باقي|متبقي|اتخرج)\w*|التخرج",
)
_CLAUSES = re.compile(
    r"[?؟!،,;؛\n]+|\.(?:\s|$)|\b(?:and|also|then|plus)\b"
    r"|(?<!\w)و\s?(?=(?:كام|عدد|اقدر|أقدر|ايه|إيه|ينفع|هل|ممكن|فاضل|اقصى|أقصى|الحد|كمان|عايز|قد)(?!\w))"
)


def _is_hour_question(clause: str) -> bool:
    text = normalize(clause)
    return bool(
        _HOURS.search(text)
        and _REGISTER.search(text)
        and (_ABOUT_ME.search(text) or _SUMMER.search(text))
        and not _OTHER_HOURS.search(text)
        and not names_course_code(clause)
    )


def hour_limit_intent(message: str) -> HourLimitIntent | None:
    """``ONLY`` when the whole message asks how many hours this student may register,
    ``PART`` when it also asks something else, ``None`` when it does not ask at all."""

    if _WHAT_IF.search(normalize(message)):
        return None
    clauses = [c for c in _CLAUSES.split(message) if c and c.strip()]
    others = [c for c in clauses if not _is_hour_question(c)]
    if len(others) == len(clauses):
        return None
    if any(names_course_code(c) or _OTHER_TOPIC.search(normalize(c)) for c in others):
        return "PART"
    return "ONLY"


def asks_hour_rule(message: str) -> bool:
    """The rule itself, or the limit at another GPA, and nothing else."""

    text = normalize(message)
    others = {m.group(0) for m in _OTHER_TOPIC.finditer(text)} - {"gpa", "معدلي"}
    return bool(
        _HOURS.search(text)
        and _REGISTER.search(text)
        and not _OTHER_HOURS.search(text)
        and not others
        and not names_course_code(message)
    )


_TOGETHER = any_phrase(r"together|at once|same (?:term|semester|time)", r"مع بعض|سوا|معا")


def asks_summer_plan(message: str) -> bool:
    """Several courses in one summer. The course check knows only main terms, so the
    summer limit has to stand next to its answer."""

    text = normalize(message)
    return bool(
        _SUMMER.search(text)
        and (len(named_course_codes(message)) > 1 or _TOGETHER.search(text))
        and not _WHAT_IF.search(text)
    )


def asks_hour_limit(message: str) -> bool:
    """True when the whole question is how many hours this student may register."""

    return hour_limit_intent(message) == "ONLY"


_ASKS_SOURCE = any_phrase(
    r"article|bylaw|regulation|page|source|rule", r"(?:ال|لل|بال)?(?:لايحه|لائحه|مصدر|صفحه|بند|قاعده)"
)


def _number(value: int | float) -> str:
    return f"{value:g}"


def _is_borrowed(regulation: Regulation, used: list[Any]) -> bool:
    return regulation is Regulation.R18 and any("2023" in (c.source_id or "") for c in used)


def _borrowed_text(language: ResponseLanguage) -> str:
    return pick(
        language,
        "These limits come from the 2023 bylaw. You follow the 2018 bylaw, and we have no 2018 source for them, so confirm the number with your advisor.",
        "هذه الحدود مأخوذة من لائحة 2023. أنت على لائحة 2018، ولا يوجد لدينا مصدر من لائحة 2018 لها، لذلك تأكد من الرقم مع مرشدك.",
        "الحدود دي من لائحة 2023. إنت على لائحة 2018، ومعندناش مصدر ليها من لائحة 2018، فاتأكد من الرقم مع مرشدك.",
    )


def _hour_verdict(lines: list[str], used: list[Any]) -> RenderedVerdict:
    return RenderedVerdict(
        call_id="hour-limit",
        source_tool="get_hour_limit",
        kind=RenderedVerdictKind.HOUR_LIMIT,
        headline=lines[0],
        details=lines[1:],
        source_basis="PLANNING",
        source_label="Credit load rule",
        authoritative=False,
        requires_human_review=False,
        citations=[
            RenderedCitation(
                source_id=c.source_id,
                page=c.source_page,
                rule_id=c.rule_id,
                approval_status=c.approval_status.value if c.approval_status else None,
                verification_status=c.verification_status.value if c.verification_status else None,
            )
            for c in used
            if c.source_id
        ],
    )


def _hour_limit_lines(
    language: ResponseLanguage,
    gpa: float,
    main: LoadBand,
    summer: LoadBand | None,
    *,
    summer_first: bool,
    borrowed: bool,
) -> list[str]:
    def en(band: LoadBand) -> str:
        return f"{_number(band.max_credit_hours)} credit hours or {band.max_course_count} courses"

    def ar(band: LoadBand, egyptian: bool) -> str:
        hours = ar_credit_hours(band.max_credit_hours, egyptian=egyptian)
        return f"{hours} أو {ar_courses(band.max_course_count, egyptian=egyptian)}"

    g = _number(gpa)
    lines: list[str] = []
    if summer is not None and summer_first:
        lines.append(pick(
            language,
            f"With your cumulative GPA of {g}, you can register up to {en(summer)} in the summer term, whichever gives you more.",
            f"بمعدلك التراكمي {g}، يمكنك تسجيل {ar(summer, False)} كحد أقصى في الفصل الصيفي، أيهما أكبر.",
            f"بالـ GPA بتاعك ({g})، أقصى حاجة تقدر تسجلها في الترم الصيفي {ar(summer, True)}، أيهما أكبر.",
        ))
        lines.append(pick(
            language,
            f"In a main term (Fall or Spring) the limit is {en(main)}.",
            f"وفي الفصل الأساسي (الخريف أو الربيع) الحد الأقصى {ar(main, False)}.",
            f"وفي الترم الأساسي (الخريف أو الربيع) الحد {ar(main, True)}.",
        ))
    else:
        lines.append(pick(
            language,
            f"With your cumulative GPA of {g}, you can register up to {en(main)} in a main term (Fall or Spring), whichever gives you more.",
            f"بمعدلك التراكمي {g}، يمكنك تسجيل {ar(main, False)} كحد أقصى في الفصل الأساسي (الخريف أو الربيع)، أيهما أكبر.",
            f"بالـ GPA بتاعك ({g})، أقصى حاجة تقدر تسجلها في الترم الأساسي (الخريف أو الربيع) {ar(main, True)}، أيهما أكبر.",
        ))
        if summer is not None:
            lines.append(pick(
                language,
                f"In the summer term the limit is {en(summer)}.",
                f"وفي الفصل الصيفي الحد الأقصى {ar(summer, False)}.",
                f"وفي الترم الصيفي الحد {ar(summer, True)}.",
            ))
    if borrowed:
        lines.append(_borrowed_text(language))
    lines.append(pick(
        language,
        "Your advisor still has to approve your registration.",
        "ويبقى التسجيل بحاجة إلى موافقة مرشدك الأكاديمي.",
        "والتسجيل لازم مرشدك الأكاديمي يوافق عليه.",
    ))
    return lines


def _hour_limit_unknown(language: ResponseLanguage) -> str:
    return pick(
        language,
        "The limit depends on your cumulative GPA, and I don't have the GPA or the approved rule I need in your record, so I won't guess a number. Please ask your academic advisor.",
        "يعتمد الحد الأقصى على معدلك التراكمي (GPA)، ولا أجد في سجلك المعدل أو القاعدة المعتمدة التي أحتاجها، لذلك لن أخمن رقمًا. اسأل مرشدك الأكاديمي.",
        "الحد الأقصى بيعتمد على الـ GPA بتاعك، ومش لاقي في سجلك الـ GPA أو القاعدة المعتمدة اللي محتاجها، فمش هخمّن رقم. اسأل مرشدك الأكاديمي.",
    )


# --------------------------------------------------------------- my GPA
_MY_GPA = any_phrase(
    r"(?:what is|whats|show me|tell me)? ?my (?:current |cumulative |latest )?c?gpa",
    r"معدلي(?: التراكمي)?|(?:ال ?)?(?:gpa|جي بي اي) (?:بتاعي|بتاعتي)",
)
_MAX_GPA_WORDS = 7


def _asks_my_gpa(message: str) -> bool:
    text = normalize(message)
    return bool(
        _MY_GPA.search(text)
        and len(text.split()) <= _MAX_GPA_WORDS
        and not _WHAT_IF.search(text)
        and not re.search(
            r"(?<!\w)(?:raise|improve|increase|affect|calculated?|need|enough|with|ارفع|احسن|ازاي|يتحسب|هيتاثر|محتاج|ينفع)(?!\w)",
            text,
        )
        and not names_course_code(message)
    )


def _gpa_text(language: ResponseLanguage, gpa: float | None) -> str:
    if gpa is None:
        return pick(
            language,
            "I can't see a cumulative GPA in your record. Import your SIS page again from the Record page, or check it on the SIS.",
            "لا أجد معدلًا تراكميًا في سجلك. أعد استيراد صفحة SIS من صفحة السجل، أو راجعه على نظام SIS.",
            "مش لاقي GPA تراكمي في سجلك. اعمل import لصفحة الـ SIS تاني من صفحة السجل، أو شوفه على الـ SIS.",
        )
    g = _number(gpa)
    return pick(
        language,
        f"Your cumulative GPA is {g}, from the SIS page you last imported. If a newer term is out, import the page again.",
        f"معدلك التراكمي {g}، من آخر صفحة SIS استوردتها. إذا ظهرت نتيجة فصل أحدث فأعد الاستيراد.",
        f"الـ GPA التراكمي بتاعك {g}، من آخر صفحة SIS عملتلها import. لو ظهرت نتيجة ترم أحدث، اعمل import تاني.",
    )


_MY_STANDING = re.compile(
    r"(?:am i|are we) (?:currently |still |now )?(?:on|under|in) (?:an? )?(?:academic )?(?:warning|probation)"
    r"|(?:what is |whats )?my (?:academic )?(?:standing|warning status)"
    r"|(?:هل )?(?:انا )?(?:عليا|عندي|علي|واخد|واخده) انذار(?: اكاديمي)?"
    r"|(?:هل )?(?:انا )?تحت (?:ال)?(?:انذار|ملاحظه)(?: الاكاديمي\w*)?"
)


def _asks_my_standing(message: str) -> bool:
    # The whole message: "what happens if..." and rules belong to the documents.
    return bool(_MY_STANDING.fullmatch(normalize(message)))


def _standing_text(
    language: ResponseLanguage, standing: str | None, reason: dict[str, Any] | None
) -> str:
    if standing not in {"WARNING", "GOOD"} or not reason:
        return pick(
            language,
            "I can't tell from your record whether you are on academic warning, so I won't guess. Please ask your academic advisor.",
            "لا أستطيع أن أعرف من سجلك هل عليك إنذار أكاديمي، لذلك لن أخمن. اسأل مرشدك الأكاديمي.",
            "مش قادر أعرف من سجلك إذا كان عليك إنذار أكاديمي، فمش هخمّن. اسأل مرشدك الأكاديمي.",
        )
    gpa, line = _number(reason["cumulative_gpa"]), f"{reason['threshold']:.2f}"
    if standing == "WARNING":
        return pick(
            language,
            f"Your cumulative GPA is {gpa}, under the academic warning line of {line}. This is calculated from the SIS page you last imported. Talk to your academic advisor before you register.",
            f"معدلك التراكمي {gpa}، وهو تحت حد الإنذار الأكاديمي {line}. هذا محسوب من آخر صفحة SIS استوردتها. تحدث مع مرشدك الأكاديمي قبل التسجيل.",
            f"الـ GPA التراكمي بتاعك {gpa}، وده تحت حد الإنذار الأكاديمي {line}. ده محسوب من آخر صفحة SIS عملتلها import. كلّم مرشدك الأكاديمي قبل ما تسجل.",
        )
    return pick(
        language,
        f"Your cumulative GPA is {gpa}, so you are not under the academic warning line of {line}. This is calculated from the SIS page you last imported, and the faculty has the final say.",
        f"معدلك التراكمي {gpa}، أي أنه ليس تحت حد الإنذار الأكاديمي {line}. هذا محسوب من آخر صفحة SIS استوردتها، والقرار النهائي للكلية.",
        f"الـ GPA التراكمي بتاعك {gpa}، يعني إنت مش تحت حد الإنذار الأكاديمي {line}. ده محسوب من آخر صفحة SIS عملتلها import، والقرار النهائي للكلية.",
    )


def _reply(
    text: str,
    *,
    review: bool = False,
    verdict: RenderedVerdict | None = None,
    status: Literal["GROUNDED", "NO_TRUSTED_FACTS"] = "GROUNDED",
) -> AdvisorResponse:
    # The text is fixed backend wording, never model prose.
    return AdvisorResponse(
        text=text,
        requires_human_review=review,
        rendered_verdicts=[verdict] if verdict else [],
        grounding=AdvisorGroundingAssessment(status=status),
    )


def support_response(level: Distress, message: str) -> AdvisorResponse:
    return _reply(support_text(level, message))


def _summer_plan_line(
    language: ResponseLanguage, codes: list[str], hours: dict[str, float | None], limit: LoadBand
) -> str | None:
    """The named courses against the summer limit; ``None`` when an hour count is unknown."""

    credits = [hours.get(code) for code in codes]
    if len(codes) < 2 or any(value is None for value in credits):
        return None
    total, count = sum(value for value in credits if value is not None), len(codes)
    ar_total = ar_credit_hours(total, egyptian=False)
    eg_total = ar_credit_hours(total, egyptian=True)
    if total > limit.max_credit_hours and count > limit.max_course_count:
        return pick(
            language,
            f"These {count} courses are {_number(total)} credit hours together, over your summer limit.",
            f"هذه المقررات ({count}) مجموعها {ar_total}، وهذا يتجاوز حدك في الفصل الصيفي.",
            f"المواد دي ({count}) مجموعها {eg_total}، وده أكتر من حدك في الترم الصيفي.",
        )
    return pick(
        language,
        f"These {count} courses are {_number(total)} credit hours together, within your summer limit.",
        f"هذه المقررات ({count}) مجموعها {ar_total}، وهذا ضمن حدك في الفصل الصيفي.",
        f"المواد دي ({count}) مجموعها {eg_total}، وده جوه حدك في الترم الصيفي.",
    )


@dataclass(frozen=True, slots=True)
class DirectAnswer:
    response: AdvisorResponse
    # False when the message also asks something the normal flow must answer.
    complete: bool = True
    # True when it must be read before the normal answer.
    first: bool = False


def _course_hours(academic_data: Any, state: Any, codes: list[str]) -> dict[str, float | None]:
    if academic_data is None or not codes:
        return {}
    courses = academic_data.list_courses(regulation=state.regulation, program=state.program)
    return {
        c.identity.course_code: c.credit_hours for c in courses if c.identity.course_code in codes
    }


def build_direct_answer_provider(
    *,
    student_repository: Any,
    load_policy: Any,
    standing_lookup: StandingLookup | None = None,
    academic_data: Any = None,
    training_weeks: Callable[[Regulation, str], int | None] | None = None,
) -> Callable[[str, str], DirectAnswer | None]:
    """``(student_id, message) -> answer`` from the student's record, the load rule
    or the fixed replies."""

    def _training(student_id: str, message: str) -> DirectAnswer | None:
        try:
            state = student_repository.get_student_state(student_id)
            weeks = training_weeks(state.regulation, str(state.program)) if state else None
        except Exception:
            logger.warning("training rule unavailable", exc_info=True)
            return None
        if weeks is None:
            return None
        text = training_weeks_text(detect_response_language(message), weeks, state.regulation.year)
        return DirectAnswer(_reply(text), only_training_weeks(message), first=True)

    def provide(student_id: str, message: str) -> DirectAnswer | None:
        if standing_lookup is not None and _asks_my_standing(message):
            try:
                standing, reason = standing_lookup(student_id)
            except Exception:
                logger.warning("standing lookup unavailable", exc_info=True)
                return None
            language = detect_response_language(message)
            text = _standing_text(language, standing, reason)
            return DirectAnswer(_reply(text, review=standing is None))
        if training_weeks is not None and asks_training_weeks(message):
            return _training(student_id, message)
        intent = hour_limit_intent(message)
        summer_plan = intent is None and asks_summer_plan(message)
        if summer_plan:
            intent = "PART"
        rule = intent is None and asks_hour_rule(message)
        if intent is None and not rule and not _asks_my_gpa(message):
            text = fixed_reply(message)
            return None if text is None else DirectAnswer(_reply(text, status="NO_TRUSTED_FACTS"))
        language = detect_response_language(message)
        try:
            state = student_repository.get_student_state(student_id)
            if state is None:
                return None
            if intent is None and not rule:
                return DirectAnswer(_reply(_gpa_text(language, state.gpa)))
            bands: dict[TermType, LoadBand | None] = {}
            sources: dict[str, Any] = {}
            table: dict[TermType, tuple[LoadBand, ...]] = {}
            for term in (TermType.MAIN, TermType.SUMMER):
                resolution = load_policy.resolve(
                    regulation=state.regulation, program=state.program, term_type=term
                )
                usable = resolution.available and state.gpa is not None
                if resolution.available:
                    policy = resolution.policy
                    table[term] = policy.main_bands if term is TermType.MAIN else policy.summer_bands
                bands[term] = resolution.policy.band_for(term, state.gpa) if usable else None
                sources.update({c.rule_id: c for c in resolution.citations})
        except Exception:
            logger.warning("direct answer lookup unavailable", exc_info=True)
            return None
        complete = intent == "ONLY" or rule
        main, summer = bands[TermType.MAIN], bands[TermType.SUMMER]
        if rule and table.get(TermType.MAIN):
            shown = [b for bands_of in table.values() for b in bands_of]
            lines = hour_rule_lines(
                language, table[TermType.MAIN], table.get(TermType.SUMMER, ()),
                claimed=claimed_gpa(message), record=state.gpa,
            )
            used = [sources[b.band_id] for b in shown if b.band_id in sources]
            if _is_borrowed(state.regulation, used):
                lines.append(_borrowed_text(language))
            return DirectAnswer(_reply("\n".join(lines), verdict=_hour_verdict(lines, used)))
        if main is None:
            return DirectAnswer(_reply(_hour_limit_unknown(language), review=True), complete)
        used = [sources[b.band_id] for b in (main, summer) if b is not None and b.band_id in sources]
        lines = _hour_limit_lines(
            language, state.gpa, main, summer,
            summer_first=bool(_SUMMER.search(normalize(message))),
            borrowed=_is_borrowed(state.regulation, used),
        )
        if _ASKS_SOURCE.search(normalize(message)):
            pages = sorted({str(c.source_page) for c in used if c.source_page is not None})
            if pages:
                page = ", ".join(pages)
                lines.insert(-1, pick(
                    language,
                    f"The rule is on page {page} of the summary of the 2023 bylaw; open the source to read it.",
                    f"القاعدة في صفحة {page} من ملخص لائحة 2023، ويمكنك فتح المصدر لقراءتها.",
                    f"القاعدة في صفحة {page} من ملخص لايحة 2023، وتقدر تفتح المصدر وتقراها.",
                ))
        if summer_plan:
            if summer is not None:
                codes = named_course_codes(message)
                line = _summer_plan_line(language, codes, _course_hours(academic_data, state, codes), summer)
                if line is not None:
                    lines.insert(0, line)
            lines.append(pick(
                language,
                "The course check below covers prerequisites and the limit of a main term, not the summer. It does not know which courses open in the summer.",
                "فحص المقررات أدناه يخص المتطلبات السابقة وحد الفصل الأساسي وليس الصيف، ولا يعرف المقررات التي تُطرح في الصيف.",
                "فحص المواد اللي تحت ده للمتطلبات وحد الترم الأساسي، مش الصيف، ومش عارف أنهي مواد بتنزل في الصيف.",
            ))
        verdict = _hour_verdict(lines, used)
        return DirectAnswer(_reply("\n".join(lines), verdict=verdict), complete, first=summer_plan)

    return provide


__all__ = [
    "AMBULANCE",
    "DirectAnswer",
    "SUPPORT_HOTLINE",
    "asks_hour_limit",
    "build_direct_answer_provider",
    "detect_distress",
    "hour_limit_intent",
    "names_course_code",
    "support_response",
    "support_text",
]
