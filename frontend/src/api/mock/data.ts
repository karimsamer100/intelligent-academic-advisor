/**
 * Sample data for mock mode. All names, IDs, grades and dates are invented.
 * Shapes match ../types.ts and ../extensions.ts exactly.
 */
import type {
  AuthAccount,
  CourseHistoryTerm,
  ReviewCase,
  StudentProfileExtras,
} from '../extensions';
import type {
  ChatLanguage,
  ChatResponse,
  GroundingStatus,
  RenderedVerdict,
  SessionDetailResponse,
  StudentSummaryResponse,
} from '../types';

const NOTICE =
  'This summary comes from the modeled academic data and is not an official graduation or degree approval. Please confirm with your academic advisor.';

// ---------------------------------------------------------------- accounts

export interface MockStudent {
  account: AuthAccount;
  summary: StudentSummaryResponse;
  extras: StudentProfileExtras;
  history: CourseHistoryTerm[];
}

const youssefHistory: CourseHistoryTerm[] = [
  {
    term_id: '2025-fall',
    label_en: 'Fall 2025',
    label_ar: 'خريف ٢٠٢٥',
    term_gpa: 3.2,
    courses: [
      { code: 'CSE141', name_en: 'Computing Fundamentals', name_ar: 'أساسيات الحوسبة', credits: 3, grade: 'A-', status: 'PASSED' },
      { code: 'PHM111', name_en: 'Calculus I', name_ar: 'التفاضل والتكامل ١', credits: 3, grade: 'B', status: 'PASSED' },
      { code: 'HUM121', name_en: 'Technical Writing', name_ar: 'الكتابة الفنية', credits: 3, grade: 'B+', status: 'PASSED' },
      { code: 'MEC111', name_en: 'Engineering Drawing', name_ar: 'الرسم الهندسي', credits: 3, grade: 'C+', status: 'PASSED' },
    ],
  },
  {
    term_id: '2026-spring',
    label_en: 'Spring 2026 · this term',
    label_ar: 'ربيع ٢٠٢٦ · الترم الحالي',
    term_gpa: null,
    courses: [
      { code: 'CSE121', name_en: 'Structured Programming', name_ar: 'البرمجة الهيكلية', credits: 3, grade: null, status: 'IN_PROGRESS' },
      { code: 'CSE142', name_en: 'Digital Logic Design', name_ar: 'تصميم المنطق الرقمي', credits: 3, grade: null, status: 'IN_PROGRESS' },
      { code: 'PHM112', name_en: 'Calculus II', name_ar: 'التفاضل والتكامل ٢', credits: 3, grade: null, status: 'IN_PROGRESS' },
      { code: 'PHM121', name_en: 'Linear Algebra', name_ar: 'الجبر الخطي', credits: 3, grade: null, status: 'IN_PROGRESS' },
      { code: 'HUM122', name_en: 'Society & Ethics', name_ar: 'المجتمع والأخلاقيات', credits: 2, grade: null, status: 'IN_PROGRESS' },
      { code: 'PHM151', name_en: 'Physics I', name_ar: 'الفيزياء ١', credits: 3, grade: null, status: 'WITHDRAWN' },
    ],
  },
];

export const MOCK_STUDENTS: Record<string, MockStudent> = {
  '2025-10473': {
    account: { role: 'student', account_id: '2025-10473', display_name: 'Youssef Adel', first_name: 'Youssef', first_sign_in: false },
    summary: {
      student_id: 'SYN-R23-PROGRESS-001',
      regulation: 'R23',
      program: 'CAIE',
      passed_courses_count: 4,
      passed_courses: ['CSE141', 'HUM121', 'MEC111', 'PHM111'],
      current_courses: ['CSE121', 'CSE142', 'HUM122', 'PHM112', 'PHM121'],
      credits: { completed: 12, required: 144, remaining: 132 },
      degree_audit: {
        status: 'NOT_SATISFIED',
        satisfied_requirements_count: 1,
        total_requirements_count: 10,
        requirement_set_status: 'INCOMPLETE',
      },
      authoritative: false,
      requires_human_review: true,
      notice: NOTICE,
    },
    extras: {
      display_name: 'Youssef Adel',
      first_name: 'Youssef',
      university_id: '2025-10473',
      level: '1',
      gpa: 3.2,
      academic_standing: 'GOOD',
      credits_in_progress: 14,
      field_training: { status: 'LOCKED', opens_at_credits: 60, weeks_completed: null, weeks_required: 8 },
    },
    history: youssefHistory,
  },
  '2026-11208': {
    account: { role: 'student', account_id: '2026-11208', display_name: 'Hana Mostafa', first_name: 'Hana', first_sign_in: true },
    summary: {
      student_id: 'SYN-R23-NEW-001',
      regulation: 'R23',
      program: 'CAIE',
      passed_courses_count: 0,
      passed_courses: [],
      current_courses: [],
      credits: { completed: 0, required: 144, remaining: 144 },
      degree_audit: {
        status: 'NOT_SATISFIED',
        satisfied_requirements_count: 0,
        total_requirements_count: 10,
        requirement_set_status: 'INCOMPLETE',
      },
      authoritative: false,
      requires_human_review: true,
      notice: NOTICE,
    },
    extras: {
      display_name: 'Hana Mostafa',
      first_name: 'Hana',
      university_id: '2026-11208',
      level: '1',
      gpa: null,
      academic_standing: 'NEW',
      credits_in_progress: null,
      field_training: { status: 'LOCKED', opens_at_credits: 60, weeks_completed: null, weeks_required: 8 },
    },
    history: [],
  },
  '2019-03381': {
    account: { role: 'student', account_id: '2019-03381', display_name: 'Omar Said', first_name: 'Omar', first_sign_in: false },
    summary: {
      student_id: 'SYN-R18-HIGH-001',
      regulation: 'R18',
      program: 'CAIE',
      passed_courses_count: 38,
      passed_courses: ['CSE111', 'CSE131', 'CSE211', 'CSE231', 'CSE251', 'CSE332'],
      current_courses: ['CSE421', 'CSE431'],
      credits: { completed: null, required: null, remaining: null },
      degree_audit: {
        status: 'UNAVAILABLE',
        satisfied_requirements_count: null,
        total_requirements_count: null,
        requirement_set_status: 'UNAVAILABLE',
      },
      authoritative: false,
      requires_human_review: true,
      notice: NOTICE,
    },
    extras: {
      display_name: 'Omar Said',
      first_name: 'Omar',
      university_id: '2019-03381',
      level: '4',
      gpa: null,
      academic_standing: null,
      credits_in_progress: null,
      field_training: { status: null, opens_at_credits: null, weeks_completed: null, weeks_required: null },
    },
    history: [],
  },
};

export const MOCK_ADVISOR: AuthAccount = {
  role: 'advisor',
  account_id: 'ST-0217',
  display_name: 'Dr. Nadia Fahmy',
  first_name: 'Nadia',
  first_sign_in: false,
};

/** Shown on the sign-in screen so testers know what to type. */
export const SAMPLE_ACCOUNTS = [
  { role: 'student' as const, account_id: '2025-10473', label: 'Youssef Adel' },
  { role: 'student' as const, account_id: '2026-11208', label: 'Hana Mostafa · first sign-in' },
  { role: 'student' as const, account_id: '2019-03381', label: 'Omar Said · Regulation 2018' },
  { role: 'advisor' as const, account_id: 'ST-0217', label: 'Dr. Nadia Fahmy' },
];

// ---------------------------------------------------------------- canned chat answers

type CannedAnswer = Omit<ChatResponse, 'session_id' | 'turn_index'>;

const GOV_EG = 'نتيجة التخطيط مبنية على بيانات محسوبة مش نهائية ومش موافقة مؤسسية.';
const GOV_EG_REVIEW = 'محتاج تأكيد من المرشد الأكاديمي قبل التسجيل.';
const GOV_EN = 'This planning result is computed from modeled data. It is not final and not an institutional approval.';
const GOV_EN_REVIEW = 'Please confirm with your academic advisor before acting on it.';

function verdict(partial: Partial<RenderedVerdict> & Pick<RenderedVerdict, 'kind' | 'headline' | 'source_tool'>): RenderedVerdict {
  return {
    call_id: 'call_1',
    requirement_ids: [],
    details: [],
    source_basis: 'PLANNING',
    source_label: 'Planning result',
    authoritative: false,
    requires_human_review: false,
    coverage: {},
    uncertainty: [],
    citations: [],
    ...partial,
  };
}

function canned(
  answer: string,
  language: ChatLanguage,
  verdicts: RenderedVerdict[],
  opts: { review?: boolean; grounding?: GroundingStatus; failed?: boolean } = {},
): CannedAnswer {
  return {
    turn_status: opts.failed ? 'failed' : 'completed',
    answer,
    language,
    requires_human_review: opts.review ?? false,
    verdicts,
    grounding_status: opts.grounding ?? (verdicts.length ? 'GROUNDED' : 'NO_TRUSTED_FACTS'),
  };
}

export const CANNED = {
  eligibilityAr: canned(
    [
      'دي نتيجة التخطيط.',
      'نتيجة التخطيط بتقول إنك مش هتقدر تسجل CSE341 دلوقتي.',
      'عشان تسجل CSE341 لازم تكون نجحت في CSE242 الأول، وإنت لسه مخدتهاش.',
      'لو نجحت في CSE242 الترم الجاي، تقدر تسجل CSE341 في الترم اللي بعده.',
      '',
      GOV_EG,
    ].join('\n'),
    'EGYPTIAN_ARABIC',
    [
      verdict({
        source_tool: 'check_course_eligibility',
        kind: 'INELIGIBLE',
        course_code: 'CSE341',
        course_name: 'Software Testing, Validation, and Verification',
        headline: 'نتيجة التخطيط بتقول إنك مش مؤهل لتسجيل CSE341.',
        details: ['المتطلب السابق CSE242 مش متحقق.'],
        citations: [{ source_id: 'SRC-BYLAW_2023_PDF', page: 161, rule_id: 'PRE-R23:CAIE:CSE341', chunk_id: null, approval_status: 'SOURCE_VERIFIED', verification_status: null }],
      }),
    ],
  ),
  eligibilityOkAr: canned(
    [
      'دي نتيجة التخطيط.',
      'تقدر تسجل CSE243 الترم ده: المتطلب السابق CSE141 متحقق.',
      '',
      GOV_EG,
    ].join('\n'),
    'EGYPTIAN_ARABIC',
    [
      verdict({
        source_tool: 'check_course_eligibility',
        kind: 'ELIGIBLE',
        course_code: 'CSE243',
        course_name: 'Computer Organization',
        headline: 'نتيجة التخطيط بتقول إنك مؤهل لتسجيل CSE243.',
        citations: [{ source_id: 'SRC-BYLAW_2023_PDF', page: 158, rule_id: 'PRE-R23:CAIE:CSE243' }],
      }),
    ],
  ),
  basketAr: canned(
    [
      'دي نتيجة فحص المجموعة.',
      'CSE243 و CSE142 مسموح بيهم.',
      'CSE322 محتاج CSE221 الأول، فالمجموعة دي مش سليمة كاملة.',
      'عدد الساعات (٩) أقل من الحد الأدنى المعتاد (١٢) ومحتاج يتراجع.',
      '',
      'متشيكش: هل المواد دي متاحة الترم ده أو بتتعارض في الجدول (بيانات الجدول مش متاحة).',
      GOV_EG_REVIEW,
    ].join('\n'),
    'EGYPTIAN_ARABIC',
    [
      verdict({
        source_tool: 'check_semester_basket',
        kind: 'BASKET_INVALID',
        headline: 'المجموعة فيها مادة مش مسموح بيها: CSE322.',
        requires_human_review: true,
        uncertainty: ['عدد الساعات (٩) أقل من الحد الأدنى المعتاد ومحتاج مراجعة المرشد.'],
        citations: [
          { source_id: 'SRC-BYLAW_2023_PDF', page: 42, rule_id: 'LOAD-R23:MIN' },
          { source_id: 'SRC-BYLAW_2023_PDF', page: 163, rule_id: 'PRE-R23:CAIE:CSE322' },
        ],
      }),
    ],
    { review: true },
  ),
  auditEn: canned(
    [
      'Here is your degree audit.',
      '- You have 132 credit hours left of the 144 required.',
      '  Degree requirements are not satisfied yet: 1 of 10 requirement groups is complete.',
      '  Completed: Humanities & university requirements (partial credit counted).',
      '  Remaining: Math & basic sciences, Computer & AI core, technical electives, field training, graduation project.',
      '',
      GOV_EN,
      GOV_EN_REVIEW,
    ].join('\n'),
    'ENGLISH',
    [
      verdict({
        source_tool: 'degree_audit',
        kind: 'REQUIREMENTS_NOT_SATISFIED',
        lead: 'You have 132 credit hours left of the 144 required.',
        headline: 'Degree requirements are not satisfied yet: 1 of 10 requirement groups is complete.',
        requires_human_review: true,
        uncertainty: ['The requirement set for this regulation is incomplete, so the audit may miss rules.'],
        citations: [{ source_id: 'SRC-BYLAW_2023_PDF', page: 12, rule_id: 'GRAD-R23:CAIE' }],
      }),
    ],
    { review: true },
  ),
  documentsEn: canned(
    [
      'The official regulations say the following about completing the program [1][3]:',
      '- "A student graduates after successfully completing 144 credit hours with a cumulative GPA of at least 2.0." (Bylaw 2023, p. 12) [1]',
      '- "Field training of no less than 8 weeks is a graduation requirement." (Bylaw 2023, p. 27) [3]',
      '',
      'These are quoted excerpts from official documents. They are not a personal approval.',
    ].join('\n'),
    'ENGLISH',
    [
      verdict({
        source_tool: 'search_official_documents',
        kind: 'DOCUMENTARY_EVIDENCE',
        source_basis: 'RAG',
        source_label: 'Official documents',
        headline: 'Relevant excerpts were found in the official bylaws.',
        citations: [
          { source_id: 'SRC-BYLAW_2023_PDF', page: 12, chunk_id: 'chk_0012_a' },
          { source_id: 'SRC-BYLAW_2023_PDF', page: 27, chunk_id: 'chk_0027_c' },
        ],
      }),
    ],
  ),
  trainingAr: canned(
    [
      'دي الخطوات اللي في اللايحة للتدريب الصيفي [1]:',
      '- "يُسمح للطالب بالتدريب الميداني بعد اجتياز ٦٠ ساعة معتمدة." (لائحة ٢٠٢٣، ص ٢٧) [1]',
      '- "يقدم الطالب طلب التدريب إلى وحدة التدريب قبل نهاية الفصل الدراسي الثاني." (لائحة ٢٠٢٣، ص ٢٨) [2]',
      '',
      'دي مقتطفات من مستندات رسمية ومش موافقة شخصية.',
    ].join('\n'),
    'EGYPTIAN_ARABIC',
    [
      verdict({
        source_tool: 'search_official_documents',
        kind: 'DOCUMENTARY_EVIDENCE',
        source_basis: 'RAG',
        source_label: 'Official documents',
        headline: 'لقينا مقتطفات من اللايحة عن التدريب الميداني.',
        citations: [
          { source_id: 'SRC-BYLAW_2023_PDF', page: 27 },
          { source_id: 'SRC-BYLAW_2023_PDF', page: 28 },
        ],
      }),
    ],
  ),
  officialAr: canned(
    [
      'أنا مساعد تخطيط، مش المرشد المعتمد، ومقدرش أدي تأكيد رسمي أو موافقة على التسجيل.',
      'التأكيد الرسمي للتخرج والتسجيل بييجي من الكلية والمرشد الأكاديمي بتاعك.',
      'أقدر أساعدك تشوف المتبقي عليك من المتطلبات لو حابب.',
    ].join('\n'),
    'EGYPTIAN_ARABIC',
    [],
    { grounding: 'SAFE_FALLBACK' },
  ),
  fallbackEn: canned(
    [
      'I could not find a trusted result for this question in your record or the official documents.',
      'Try asking about a specific course code, your remaining credits, or a regulation topic.',
    ].join('\n'),
    'ENGLISH',
    [],
    { grounding: 'NO_TRUSTED_FACTS' },
  ),
  fallbackAr: canned(
    [
      'ملقتش نتيجة موثوقة للسؤال ده في سجلك أو في المستندات الرسمية.',
      'جرب تسأل عن مادة بكودها، أو الساعات المتبقية عليك، أو موضوع في اللايحة.',
    ].join('\n'),
    'EGYPTIAN_ARABIC',
    [],
    { grounding: 'NO_TRUSTED_FACTS' },
  ),
  failedEn: canned(
    'The advisor could not safely complete the request. No trusted result was produced, so nothing is shown. Please try again.',
    'ENGLISH',
    [],
    { failed: true, grounding: 'SAFE_FALLBACK' },
  ),
  failedAr: canned(
    'المساعد مقدرش يكمل الطلب بأمان، ومفيش نتيجة موثوقة تتعرض. جرب تاني.',
    'EGYPTIAN_ARABIC',
    [],
    { failed: true, grounding: 'SAFE_FALLBACK' },
  ),
};

// ---------------------------------------------------------------- seeded history

export function seedSessions(): SessionDetailResponse[] {
  return [
    {
      session_id: '0d9c4b4e-6b1a-4d7e-9a51-2f6a1c3e8b10',
      title: 'Run a degree audit for me',
      created_at: '2026-12-09T14:20:11Z',
      updated_at: '2026-12-09T14:21:02Z',
      turns: [
        {
          turn_index: 1,
          user_message: 'Run a degree audit for me and tell me how many credit hours I still have left.',
          assistant_answer: CANNED.auditEn.answer,
          created_at: '2026-12-09T14:21:02Z',
          requires_human_review: true,
          authoritative: false,
          response_mode: 'composed',
          composition_status: 'COMPOSED',
          tools_used: ['degree_audit'],
          citations: [{ source_id: 'SRC-BYLAW_2023_PDF', page: 12 }],
          provenance_attached: true,
        },
      ],
    },
    {
      session_id: '3f2c9a4e-8d2b-4f61-b0c7-5e9a7d1f2c33',
      title: 'إيه المتطلبات السابقة لمادة CSE341؟',
      created_at: '2026-12-08T09:02:40Z',
      updated_at: '2026-12-08T09:04:12Z',
      turns: [
        {
          turn_index: 1,
          user_message: 'إيه المتطلبات السابقة لمادة CSE341؟',
          assistant_answer:
            'دي معلومات المادة.\nCSE341 (Software Testing, Validation, and Verification): ٣ ساعات معتمدة.\nالمتطلب السابق: CSE242.\n\nمعلومات المادة من البيانات المحسوبة ومش موافقة مؤسسية.',
          created_at: '2026-12-08T09:03:01Z',
          requires_human_review: false,
          authoritative: false,
          response_mode: 'composed',
          composition_status: 'COMPOSED',
          tools_used: ['get_course_information'],
          citations: [{ source_id: 'SRC-BYLAW_2023_PDF', page: 161 }],
          provenance_attached: true,
        },
        {
          turn_index: 2,
          user_message: 'طب ينفع أسجله الترم ده؟',
          assistant_answer: CANNED.eligibilityAr.answer,
          created_at: '2026-12-08T09:04:12Z',
          requires_human_review: false,
          authoritative: false,
          response_mode: 'composed',
          composition_status: 'COMPOSED',
          tools_used: ['check_course_eligibility'],
          citations: [{ source_id: 'SRC-BYLAW_2023_PDF', page: 161 }],
          provenance_attached: true,
        },
      ],
    },
  ];
}

// ---------------------------------------------------------------- advisor side

const youssefSnapshot = {
  student_id: 'SYN-R23-PROGRESS-001',
  university_id: '2025-10473',
  display_name: 'Youssef Adel',
  first_name: 'Youssef',
  regulation: 'R23',
  program: 'CAIE',
  level: '1',
  gpa: 3.2,
  academic_standing: 'GOOD' as const,
  credits_completed: 12,
  credits_required: 144,
  credits_in_progress: 14,
};

const mariamSnapshot = {
  student_id: 'SYN-R23-WARN-002',
  university_id: '2023-08812',
  display_name: 'Mariam Khaled',
  first_name: 'Mariam',
  regulation: 'R23',
  program: 'CAIE',
  level: '2',
  gpa: 1.84,
  academic_standing: 'WARNING' as const,
  credits_completed: 58,
  credits_required: 144,
  credits_in_progress: 15,
};

export const MOCK_ADVISOR_STUDENTS = [
  { ...youssefSnapshot },
  { ...mariamSnapshot },
  {
    student_id: 'SYN-R23-WARN-003',
    university_id: '2023-07154',
    display_name: 'Karim Hassan',
    first_name: 'Karim',
    regulation: 'R23',
    program: 'CAIE',
    level: '2',
    gpa: 1.91,
    academic_standing: 'WARNING' as const,
    credits_completed: 61,
    credits_required: 144,
    credits_in_progress: 12,
  },
  {
    student_id: 'SYN-R23-GOOD-004',
    university_id: '2024-02290',
    display_name: 'Salma Ibrahim',
    first_name: 'Salma',
    regulation: 'R23',
    program: 'CAIE',
    level: '2',
    gpa: 3.61,
    academic_standing: 'GOOD' as const,
    credits_completed: 70,
    credits_required: 144,
    credits_in_progress: 17,
  },
  {
    student_id: 'SYN-R23-WARN-005',
    university_id: '2022-05517',
    display_name: 'Ahmed Fathy',
    first_name: 'Ahmed',
    regulation: 'R23',
    program: 'CAIE',
    level: '3',
    gpa: 1.97,
    academic_standing: 'WARNING' as const,
    credits_completed: 92,
    credits_required: 144,
    credits_in_progress: 15,
  },
  {
    student_id: 'SYN-R18-HIGH-001',
    university_id: '2019-03381',
    display_name: 'Omar Said',
    first_name: 'Omar',
    regulation: 'R18',
    program: 'CAIE',
    level: '4',
    gpa: null,
    academic_standing: null,
    credits_completed: null,
    credits_required: null,
    credits_in_progress: null,
  },
];

export function seedCases(): Array<ReviewCase & { private_note: string }> {
  return [
    {
      case_id: 'C-0139',
      status: 'IN_REVIEW',
      created_at: '2026-12-10T16:05:00Z',
      opened_at: '2026-12-10T18:30:00Z',
      reviewed_at: null,
      student: mariamSnapshot,
      issue: 'أنا تحت الإنذار الأكاديمي. أعيد أنهي مواد وأسجل كام ساعة الترم الجاي عشان أطلع من الإنذار؟',
      review_reasons: ['اختيار المواد اللي تتعاد وعدد الساعات تحت الإنذار محتاج قرار من المرشد.'],
      assistant_answer: [
        'دي نتيجة التخطيط.',
        'معدلك التراكمي ١٫٨٤، وده تحت ٢٫٠، فإنت تحت الإنذار الأكاديمي.',
        'المواد اللي ممكن تتعاد لتحسين المعدل: PHM112 (D) و CSE221 (D+).',
        'الحد الأقصى للساعات تحت الإنذار مش متاح في البيانات المحسوبة.',
        '',
        GOV_EG,
        GOV_EG_REVIEW,
      ].join('\n'),
      answer_language: 'EGYPTIAN_ARABIC',
      results: [
        { kind: 'REQUIRES_HUMAN_REVIEW', headline: 'عدد الساعات المسموح بيه تحت الإنذار محتاج مراجعة المرشد.' },
        { kind: 'COURSE_INFORMATION', headline: 'PHM112 و CSE221 ممكن يتعادوا لتحسين المعدل.' },
      ],
      citations: [{ source_id: 'SRC-BYLAW_2023_PDF', page: 44, rule_id: 'WARN-R23:LOAD' }],
      student_note: 'عندي شغل جزئي الترم الجاي فمحتاجة حمل معقول.',
      advisor_reply: null,
      private_note: '',
    },
    {
      case_id: 'C-0131',
      status: 'IN_REVIEW',
      created_at: '2026-12-08T11:12:00Z',
      opened_at: '2026-12-09T09:40:00Z',
      reviewed_at: null,
      student: youssefSnapshot,
      issue: 'Can I withdraw from PHM151 again this term? I already withdrew from it once.',
      review_reasons: ['A second withdrawal from the same course needs advisor approval.'],
      assistant_answer: [
        'This is what the documents say about withdrawal [1]:',
        '- "A student may withdraw from a course before the end of week 10." (Bylaw 2023, p. 39) [1]',
        'The documents do not say whether a second withdrawal from the same course is allowed.',
        '',
        'These are quoted excerpts from official documents. They are not a personal approval.',
        GOV_EN_REVIEW,
      ].join('\n'),
      answer_language: 'ENGLISH',
      results: [{ kind: 'DOCUMENTARY_EVIDENCE', headline: 'Relevant excerpts were found about withdrawal.' }],
      citations: [{ source_id: 'SRC-BYLAW_2023_PDF', page: 39 }],
      student_note: 'I had a health issue in week 6.',
      advisor_reply: null,
      private_note: 'Ask for the medical note before approving.',
    },
    {
      case_id: 'C-0117',
      status: 'REVIEWED',
      created_at: '2026-11-28T13:00:00Z',
      opened_at: '2026-11-29T10:00:00Z',
      reviewed_at: '2026-11-30T12:15:00Z',
      student: youssefSnapshot,
      issue: 'Does HUM122 count toward the university requirements or is it an elective?',
      review_reasons: ['The course could be counted in two requirement groups.'],
      assistant_answer: [
        'Here is the course information.',
        'HUM122 (Society & Ethics): 2 credit hours.',
        'It appears in the Humanities & university requirements group.',
        '',
        'Course information comes from modeled data. It is not an institutional approval.',
      ].join('\n'),
      answer_language: 'ENGLISH',
      results: [{ kind: 'COURSE_INFORMATION', headline: 'HUM122 is listed under Humanities & university requirements.' }],
      citations: [{ source_id: 'SRC-BYLAW_2023_PDF', page: 18 }],
      student_note: null,
      advisor_reply: {
        text: 'Yes, HUM122 counts toward the university requirements for your regulation. You don’t need another humanities course for that group.',
        sent_at: '2026-11-30T12:15:00Z',
        advisor_name: 'Dr. Nadia Fahmy',
      },
      private_note: '',
    },
  ];
}
