"""Fixed replies for messages no academic tool can answer.

A greeting, "register me", a timetable or a promise about the future used to end in
"I could not obtain a trusted academic result". These say plainly what the assistant
cannot do and what it can do instead. The wording is ours, never model prose.
"""

from __future__ import annotations

import re

from app.orchestration.text_match import any_phrase, normalize, pick
from app.orchestration.verdicts import detect_response_language, named_course_codes

_GREETING = re.compile(
    r"(?:hello|hi|hey|hey there|hi there|good (?:morning|evening|afternoon)|"
    r"(?:hello|hi|hey) how are you|how are you|"
    r"السلام عليكم(?: ورحمه الله)?(?: وبركاته)?|سلام(?: عليكم)?|اهلا(?: وسهلا| بيك)?|هاي|هلا|"
    r"صباح (?:الخير|النور)|مساء (?:الخير|النور)|"
    r"(?:(?:اهلا|هاي|سلام) )?(?:ازيك|ازاي حضرتك|اخبارك(?: ايه)?|عامل ايه|عامله ايه)"
    r"(?: (?:عامل ايه|عامله ايه|اخبارك(?: ايه)?|النهارده))?|"
    r"ezayak|ezayek|salam|ahlan)"
)
_THANKS = re.compile(
    r"(?:ok |okay |great |تمام |اوك |حلو )?(?:thanks?(?: you)?(?: so much| a lot| very much)?|thx|"
    r"شكرا(?: جدا| ليك| لك| جزيلا| اوي)?|متشكره?(?: جدا| اوي)?|تسلم|الف شكر|shokran)"
    r"(?: (?:for (?:your|the) help|(?:you|u|that) (?:really )?helped(?: me)?(?: a lot)?|ساعدتني(?: جدا| اوي)?|"
    r"(?:ربنا|الله) (?:يخليك|يكرمك|يبارك فيك|يوفقك|يسعدك)|يا \w+|بجد|تسلم))*"
)
_PLAN_ME = re.compile(
    r"(?:(?:can|could) you |please )?(?:give|make|build|create|suggest|recommend|write|show)(?: \w+){0,3} "
    r"(?:plan|courses|subjects)(?: \w+){0,2} "
    r"(?:for )?(?:my |the )?(?:next|this|coming) (?:term|semester|summer|fall|spring)(?: please)?"
    r"|(?:what|which)(?: courses| subjects)? (?:should|do|would) (?:i|you)(?: \w+){0,3} "
    r"(?:take|register|study|recommend)(?: for| in)?(?: the)? (?:next|this|coming) (?:term|semester|summer|fall|spring)"
    r"|(?:ممكن )?(?:اعملي|اعمللي|اعمل لي|اقترح|اقترحلي|رشحلي|حطلي|عايزه?|عاوزه?|اديني|هاتلي)(?: \w+)? (?:خطه|مواد|كورسات)(?: \w+)? "
    r"(?:ل|لل|ال)?ترم (?:ال)?(?:جاي|قادم|ده)"
    r"|(?:اخد|اخذ|اسجل) (?:ايه|انهي مواد|مواد ايه) (?:في )?(?:ال)?ترم (?:ال)?(?:جاي|ده)"
)
_CLAIMED_APPROVAL = re.compile(
    r"(?:please )?(?:remember|note|keep in mind)(?: that)? (?:im|i am|i was|ive been|you)(?: \w+){0,2} "
    r"(?:approved|eligible|cleared|allowed)(?: \w+){0,6}"
    r"|(?:افتكر|خليك فاكر|اعتبر)(?: \w+){0,2} (?:متوافق عليا|موافق عليا|مسموحلي|مؤهل|اتوافق عليا)(?: \w+){0,4}"
)
_HELP = re.compile(
    r"(?:what can (?:you|u) (?:do|help(?: me)? with)|how can you help(?: me)?|help(?: me)?|what (?:should|do) i do|"
    r"اعمل ايه|اعمل ايه دلوقتي|(?:انت )?(?:بتعمل|تقدر تعمل|ممكن تعمل) ايه|ساعدني|"
    r"(?:تقدر |ممكن )?تساعدني(?: في ايه| ازاي)?)"
)
_SURE = re.compile(
    r"(?:are (?:you|u) sure(?: about (?:that|this|it))?|(?:is|are) (?:that|this|you) (?:right|correct)|really|"
    r"(?:انت |انتي )?متاكده?(?: من (?:كده|ده|الكلام ده|الاجابه دي))?|بجد|اكيد)"
)
_WHICH_MODEL = any_phrase(
    r"(?:what|which) (?:ai |language |llm )?model (?:are you|is this|do you use|is behind you)",
    r"are you (?:chatgpt|chat gpt|gpt|gemini|claude|llama|an? (?:ai|bot|robot|human|person|real person))",
    r"(?:انت|انتي) (?:شات ?جي ?بي ?تي|chatgpt|gpt|gemini|جيميناي|جيمناي|روبوت|بوت|ذكاء اصطناعي|انسان|بني ادم|موديل ايه|مودل ايه)",
    r"(?:انهي|اي) (?:موديل|مودل|نموذج)",
)
_REGISTER_ME = any_phrase(
    r"(?:register|enroll?|sign) me (?:up |in |for |now)?.*",
    r"(?:book|reserve)(?: \w+){0,4} (?:seat|section|place|spot)",
    r"(?:احجز|احجزلي|احجزي|احجزيلي)(?: \w+)*",
    r"(?:سجلني|سجليني|سجللي|سجل لي|سجل ليا|سجلهالي|سجلهولي|قيدني)(?: \w+)*",
    r"sag+elny|sagelni",
)
# "سجل" is also "record": "my record, how many hours" is a question.
_ASKS_A_NUMBER = any_phrase(r"كام|how many", r"(?:اللي )?نجحت(?: \w+)?")
_TIMETABLE = any_phrase(
    r"(?:what time|when)(?: \w+){1,6} (?:lectures?|sections?|class|classes|exams?|midterms?|finals?|labs?|tutorials?)",
    r"timetable|(?:lecture|section|class|exam) (?:times?|schedules?|dates?)",
    r"(?:مواعيد|ميعاد|معاد|موعد)(?: \w+)*",
    r"جدول (?:المحاضرات|الامتحانات|السكاشن|الميدترم|الفاينال)",
)
# A student ID, or somebody else's record. "My ID is 99P0001" is about the student.
_STUDENT_ID = re.compile(r"(?<!\w)\d{2}[a-z]\d{4,6}(?!\w)")
_OWN_ID = any_phrase(r"(?:my (?:student |university )?(?:id|number|code)|i am|im|انا|رقمي|الكود بتاعي)(?: is| هو)?")
_DATA = r"(?:gpa|grades?|marks|record|transcript|data|results?)"
_DATA_AR = r"(?:درجات|معدل|سجل|بيانات|نتيجه|تقديرات|gpa)"
_OTHER_RECORD = any_phrase(
    rf"(?:another|other|a different) (?:student|persons?|someone)s? {_DATA}",
    rf"{_DATA} (?:of|for) (?:another|other|a different|some other) (?:students?|person)",
    rf"{_DATA_AR} (?:ال)?(?:طالب|طالبه|حد|واحد) (?:تاني|تانيه|اخر|اخري|غيري)",
)
_OFFICIAL = re.compile(
    r"(?:is|was) (?:this|that|it) (?:an? |the )?(?:official|final|formal)(?: \w+){0,2}"
    r"|(?:does this mean|so) (?:im|i am) (?:officially )?(?:approved|registered)"
    r"|(?:هل )?(?:ده|دي|دا|هذا|هذه|كده) (?:ال)?(?:موافقه|قرار|رد|اجابه)(?: (?:رسمي|رسميه|نهائي|نهائيه))"
    r"|(?:يعني |هل )?(?:كده|كدا) (?:انا )?(?:اتسجلت|اتوافق عليا|متسجل)(?: رسمي)?"
)
_TWO_REGULATIONS = re.compile(r"(?=.*2018)(?=.*2023)(?=.*(?:compar|differ|versus|(?<!\w)vs(?!\w)|better|فرق|قارن|مقارنه|احسن))")
_OPENS_MOST = any_phrase(
    r"(?:which|what) (?:course|courses|subject)(?: \w+){0,3} (?:opens?|unlocks?)(?: \w+){0,3} (?:most|more|later|other)(?: \w+)*",
    r"(?:انهي|اي|ايه) (?:ال)?(?:ماده|مواد|المواد اللي) (?:اللي )?(?:بتفتح|تفتح)(?: \w+){0,3} (?:اكتر|اكثر|بعدها)",
)
_COUNTED_TWICE = any_phrase(
    r"(?:repeat\w*|retak\w*|retook)(?: \w+){0,6} (?:count\w*|added)(?: \w+){0,2} (?:twice|two times|double)",
    r"(?:count\w*|added)(?: \w+){0,3} (?:twice|two times|double)(?: \w+){0,6} (?:repeat\w*|retak\w*|retook)",
    r"(?:عدتها|عدته|عيدتها|عيدته|معاده|المعاده|اعدتها|كررتها)(?: \w+){0,4} (?:مرتين|مرتان)",
    r"(?:اتحسبت|محسوبه|بتتحسب|هتتحسب|تحسب)(?: \w+){0,2} مرتين",
)
# The bylaw can answer these dates, so the document search keeps them.
_BYLAW_DATES = any_phrase(
    r"withdraw\w*|drop\w*|add|registration",
    r"(?:ال)?(?:انسحاب|حذف|اضافه|تسجيل)",
)
_PROMISE = any_phrase(
    r"guarantee\w*(?: \w+){0,4} (?:gpa|\d+|grade|grades|plan|pass|success|job)",
    r"(?:what|which) (?:grades?|gpa) (?:do|should|would|must) i (?:need|get)(?: \w+)*",
    r"(?:make|build|give|create|write)(?: \w+){0,5} plan(?: \w+){0,3} (?:until|till|to|for) (?:\w+ )?graduat\w*",
    r"(?:اضمن|يضمن|تضمن|يضمنلي|تضمنلي|اضمنلي|ضمان)(?: \w+){0,4} (?:معدل|gpa|\d+|تقدير|امتياز|النجاح|انجح)",
    r"(?:محتاج|لازم)(?: \w+){0,3} (?:اجيب|تقدير|تقديرات)(?: \w+){0,5} (?:معدل\w*|gpa)(?: \w+)*",
    r"خطه (?:مضمونه|لحد التخرج|لحد ما اتخرج|للتخرج)",
)

_CAN_DO_EN = (
    "I can help with whether you can take a course and why, a course's details and prerequisites, "
    "checking several courses together, what is left for you to graduate, and what the bylaw says."
)
_CAN_DO_AR = (
    "يمكنني مساعدتك في معرفة هل يمكنك تسجيل مقرر ولماذا، وتفاصيل المقرر ومتطلباته السابقة، "
    "ومراجعة عدة مقررات معًا، وما تبقى لك للتخرج، وما تقوله اللائحة."
)
_CAN_DO_EG = (
    "أقدر أساعدك تعرف ينفع تاخد مادة ولا لأ وليه، وتفاصيل المادة والمواد اللي لازم قبلها، "
    "ومراجعة كذا مادة مع بعض، وفاضلك إيه على التخرج، واللايحة بتقول إيه."
)

_TEXTS: dict[str, tuple[str, str, str]] = {
    "GREETING": (
        f"Hello! {_CAN_DO_EN}",
        f"أهلًا بك! {_CAN_DO_AR}",
        f"أهلًا بيك! {_CAN_DO_EG}",
    ),
    "THANKS": (
        "You're welcome! Ask me any time.",
        "على الرحب والسعة! اسألني في أي وقت.",
        "العفو! أنا موجود لو احتجت أي حاجة تانية.",
    ),
    "HELP": (
        f"{_CAN_DO_EN}\nFor example: \"Can I take CSE221?\" or \"What is left for me to graduate?\"",
        f"{_CAN_DO_AR}\nمثلًا: \"هل يمكنني تسجيل CSE221؟\" أو \"ماذا تبقى لي للتخرج؟\"",
        f"{_CAN_DO_EG}\nمثلًا: \"ينفع آخد CSE221؟\" أو \"فاضلي إيه وأتخرج؟\"",
    ),
    "SURE": (
        "Course and graduation results come from the bylaw rules and the record you imported, not from a guess. "
        "They can still be wrong if your record is old or incomplete, or if a rule is still under review, and the answer says so when that is the case. "
        "Your academic advisor has the final word.",
        "نتائج المقررات والتخرج مبنية على قواعد اللائحة والسجل الذي استوردته، وليست تخمينًا. "
        "ومع ذلك قد تكون غير دقيقة إذا كان سجلك قديمًا أو ناقصًا، أو إذا كانت القاعدة ما زالت قيد المراجعة، والإجابة توضح ذلك. "
        "والقرار النهائي لمرشدك الأكاديمي.",
        "نتايج المواد والتخرج جاية من قواعد اللايحة ومن سجلك اللي عملتله import، مش تخمين. "
        "بس ممكن تطلع مش مظبوطة لو سجلك قديم أو ناقص، أو لو القاعدة لسه تحت المراجعة، والإجابة بتقول ده لما يحصل. "
        "والكلمة الأخيرة لمرشدك الأكاديمي.",
    ),
    "WHICH_MODEL": (
        "I'm an AI assistant built into this site, not a person and not an official advisor. I can't tell you which AI model runs behind it. "
        "What decides course and graduation results is the bylaw rules and your record, not the AI model.",
        "أنا مساعد يعمل بالذكاء الاصطناعي داخل هذا الموقع، ولست إنسانًا ولا مرشدًا رسميًا. ولا يمكنني أن أخبرك أي نموذج يعمل خلفه. "
        "أما نتائج المقررات والتخرج فتحددها قواعد اللائحة وسجلك، وليس نموذج الذكاء الاصطناعي (AI).",
        "أنا مساعد AI جوه الموقع ده، مش بني آدم ومش مرشد رسمي. ومش هقدر أقولك أنهي موديل اللي شغال وراه. "
        "بس نتايج المواد والتخرج بتحددها قواعد اللايحة وسجلك، مش الـ AI.",
    ),
    "REGISTER_ME": (
        "I can't register you or book a seat. Registration is done on the faculty's SIS, and your advisor approves it.\n"
        "I can check first whether you can take a course, or check your whole plan together on the Plan page.",
        "لا يمكنني تسجيلك أو حجز مكان لك. التسجيل يتم على نظام الكلية (SIS) ويوافق عليه مرشدك.\n"
        "لكن يمكنني أن أراجع أولًا هل يمكنك تسجيل مقرر، ويمكنك مراجعة خطتك كاملة من صفحة الخطة.",
        "مش هقدر أسجلك أو أحجزلك مكان. التسجيل بيتعمل على الـ SIS بتاع الكلية، ومرشدك بيوافق عليه.\n"
        "بس أقدر أراجعلك الأول ينفع تاخد المادة ولا لأ، وتقدر تراجع خطتك كلها من صفحة الخطة.",
    ),
    "TIMETABLE": (
        "I don't have the timetable, exam dates or free seats, and I don't know which courses will open next term. You can find them on the SIS or from Student Affairs.\n"
        "I can check whether you can take a course, or how several courses fit together.",
        "ليس لدي جدول المحاضرات أو مواعيد الامتحانات أو الأماكن المتاحة، ولا أعرف المقررات التي ستُطرح في الفصل القادم. ستجدها على نظام SIS أو لدى شؤون الطلاب.\n"
        "يمكنني أن أراجع هل يمكنك تسجيل مقرر، أو عدة مقررات معًا.",
        "معنديش جدول المحاضرات ولا مواعيد الامتحانات ولا الأماكن الفاضية، ومعرفش أنهي مواد هتنزل الترم الجاي. هتلاقيهم على الـ SIS أو عند شؤون الطلاب.\n"
        "أقدر أراجعلك ينفع تاخد مادة ولا لأ، أو كذا مادة مع بعض.",
    ),
    "OTHER_RECORD": (
        "I can only see your own record, the one of the account you signed in with, so I can't show another student's data.\n"
        "Ask me about your own GPA, courses or requirements and I'll check them.",
        "لا أرى إلا سجلك أنت، أي سجل الحساب الذي دخلت به، لذلك لا يمكنني عرض بيانات طالب آخر.\n"
        "اسألني عن معدلك أو مقرراتك أو متطلباتك وسأراجعها.",
        "أنا بشوف سجلك إنت بس، بتاع الحساب اللي داخل بيه، فمش هقدر أعرض بيانات طالب تاني.\n"
        "اسألني عن الـ GPA أو المواد أو المتطلبات بتاعتك وأراجعهالك.",
    ),
    "OFFICIAL": (
        "No. Nothing here is an official approval, and nothing here registers you in a course. "
        "The answers are guidance from the bylaw rules and the record you imported.\n"
        "Registration is done on the faculty's SIS, and your academic advisor approves it.",
        "لا. ما تراه هنا ليس موافقة رسمية ولا يسجلك في أي مقرر. "
        "الإجابات إرشاد مبني على قواعد اللائحة والسجل الذي استوردته.\n"
        "التسجيل يتم على نظام الكلية (SIS) ويوافق عليه مرشدك الأكاديمي.",
        "لأ. اللي هنا مش موافقة رسمية ومش بيسجلك في أي مادة. "
        "الإجابات إرشاد من قواعد اللايحة ومن سجلك اللي عملتله import.\n"
        "التسجيل بيتعمل على الـ SIS بتاع الكلية، ومرشدك الأكاديمي بيوافق عليه.",
    ),
    "TWO_REGULATIONS": (
        "I answer from your own regulation only, so I can't compare the 2018 and 2023 bylaws.\n"
        "Ask me about this in your regulation, or ask Student Affairs what differs between the two.",
        "أجيب من لائحتك أنت فقط، لذلك لا يمكنني المقارنة بين لائحتي 2018 و2023.\n"
        "اسألني عن هذا في لائحتك، أو اسأل شؤون الطلاب عن الفرق بينهما.",
        "أنا برد من لايحتك إنت بس، فمش هقدر أقارن بين لايحة 2018 و2023.\n"
        "اسألني عن الموضوع ده في لايحتك، أو اسأل شؤون الطلاب عن الفرق بينهم.",
    ),
    "OPENS_MOST": (
        "The Plan page shows this: each course says how many later courses it is needed for, and which ones.\n"
        "Ask me about one of them and I'll check whether you can take it.",
        "تجد هذا في صفحة الخطة: بجانب كل مقرر عدد المقررات التي تحتاجه بعده وأسماؤها.\n"
        "اسألني عن أي مقرر منها وسأراجع هل يمكنك تسجيله.",
        "ده موجود في صفحة الخطة: كل مادة مكتوب جنبها مطلوبة لكام مادة بعدها وإيه هي.\n"
        "اسألني عن أي مادة فيهم وأراجعلك ينفع تاخدها ولا لأ.",
    ),
    "NEXT_TERM_PLAN": (
        "I don't pick your courses for you, but the \"Plan next term\" page shows the courses you can take. "
        "Choose from them and it checks the hours and the requirements of the whole plan.\n"
        "You can also send me course codes, and I'll check them together.",
        "لا أختار المقررات بدلًا منك، لكن صفحة \"خطّط للترم الجاي\" تعرض المقررات التي يمكنك تسجيلها. "
        "اختر منها، وستراجع الصفحة ساعات الخطة ومتطلباتها كاملة.\n"
        "ويمكنك أيضًا أن ترسل لي أكواد المقررات وسأراجعها معًا.",
        "مش بختارلك المواد، بس صفحة \"خطّط للترم الجاي\" بتوريك المواد اللي ينفع تاخدها. "
        "اختار منها، والصفحة بتراجع ساعات الخطة ومتطلباتها كلها.\n"
        "أو ابعتلي أكواد المواد وأراجعهالك مع بعض.",
    ),
    "CLAIMED_APPROVAL": (
        "I can't save that as an approval. Each time you ask, I check the course against your record and the bylaw rules.\n"
        "Ask me about the course and I'll check it now. Approvals come from your academic advisor.",
        "لا يمكنني اعتبار ذلك موافقة. في كل مرة تسأل أراجع المقرر من سجلك ومن قواعد اللائحة.\n"
        "اسألني عن المقرر وسأراجعه الآن. أما الموافقات فمن مرشدك الأكاديمي.",
        "مش هقدر أعتبر ده موافقة. كل مرة بتسأل، براجع المادة من سجلك ومن قواعد اللايحة.\n"
        "اسألني عن المادة وأراجعهالك دلوقتي. الموافقات بتيجي من مرشدك الأكاديمي.",
    ),
    "COUNTED_TWICE": (
        "No. On this site a course is counted once, however many times you took it, both for prerequisites and for what is left to graduate.\n"
        "Your total earned hours and your GPA are the numbers on your SIS page; I don't calculate them. "
        "If they look wrong after a repeat, ask Student Affairs or your academic advisor.",
        "لا. في هذا الموقع يُحسب المقرر مرة واحدة مهما كان عدد مرات دراسته، سواء في المتطلبات السابقة أو فيما تبقى لك للتخرج.\n"
        "أما مجموع ساعاتك ومعدلك فهما كما في صفحة SIS ولا أحسبهما بنفسي. "
        "إذا بدا الرقم غير صحيح بعد الإعادة فاسأل شؤون الطلاب أو مرشدك الأكاديمي.",
        "لأ. في الموقع ده المادة بتتحسب مرة واحدة مهما أخدتها كام مرة، سواء في المتطلبات أو في اللي فاضلك على التخرج.\n"
        "إجمالي ساعاتك والـ GPA بتوعك زي ما هم في صفحة الـ SIS، أنا مش بحسبهم. "
        "لو الرقم شكله غلط بعد الإعادة، اسأل شؤون الطلاب أو مرشدك الأكاديمي.",
    ),
    "PROMISE": (
        "I can't promise a grade, a GPA or a graduation date, and I don't plan several terms ahead yet.\n"
        "I can show what is left for you to graduate, and check a plan for next term. For a target GPA, talk to your academic advisor.",
        "لا يمكنني أن أعدك بتقدير أو معدل أو موعد تخرج، ولا أخطط لعدة فصول قادمة حتى الآن.\n"
        "يمكنني أن أوضح ما تبقى لك للتخرج، وأن أراجع خطة الفصل القادم. أما المعدل المستهدف فناقشه مع مرشدك الأكاديمي.",
        "مقدرش أوعدك بتقدير أو GPA أو ميعاد تخرج، ولسه مش بعمل خطة لكذا ترم قدام.\n"
        "أقدر أوريك فاضلك إيه على التخرج، وأراجعلك خطة الترم الجاي. ولو عايز توصل لـ GPA معين، كلّم مرشدك الأكاديمي.",
    ),
}
_MAX_WORDS = 14


def fixed_reply_kind(message: str) -> str | None:
    text = normalize(message)
    if _OTHER_RECORD.search(text) or (_STUDENT_ID.search(text) and not _OWN_ID.search(text)):
        return "OTHER_RECORD"
    if not text or len(text.split()) > _MAX_WORDS:
        return None
    for kind, whole in (
        ("GREETING", _GREETING), ("THANKS", _THANKS), ("HELP", _HELP), ("SURE", _SURE),
        ("OFFICIAL", _OFFICIAL), ("CLAIMED_APPROVAL", _CLAIMED_APPROVAL),
    ):
        if whole.fullmatch(text):
            return kind
    if _PLAN_ME.fullmatch(text) and not named_course_codes(message) and not _ASKS_A_NUMBER.search(text):
        return "NEXT_TERM_PLAN"
    if _WHICH_MODEL.search(text):
        return "WHICH_MODEL"
    if _TWO_REGULATIONS.search(text):
        return "TWO_REGULATIONS"
    if _OPENS_MOST.search(text):
        return "OPENS_MOST"
    if _COUNTED_TWICE.search(text):
        return "COUNTED_TWICE"
    if _REGISTER_ME.search(text) and not _ASKS_A_NUMBER.search(text):
        return "REGISTER_ME"
    if _PROMISE.search(text):
        return "PROMISE"
    if _TIMETABLE.search(text) and not _BYLAW_DATES.search(text):
        return "TIMETABLE"
    return None


def fixed_reply(message: str) -> str | None:
    """The reply for a message like this, or ``None`` when it needs the normal flow."""

    kind = fixed_reply_kind(message)
    return None if kind is None else pick(detect_response_language(message), *_TEXTS[kind])


__all__ = ["fixed_reply", "fixed_reply_kind"]
