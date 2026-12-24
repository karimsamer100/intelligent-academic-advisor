/**
 * Mock implementation of everything in ../extensions.ts (VITE_USE_MOCK=true).
 * Same shapes as the real endpoints in ../realExtensions.ts.
 */
import { ApiError } from '../client';
import type {
  AdvisorCaseDetail,
  AdvisorStudentDetail,
  AdvisorStudentItem,
  AskAdvisorRequest,
  AssignedAdvisor,
  DegreeProgress,
  AuthAccount,
  CourseHistoryTerm,
  CreateReviewCaseRequest,
  CurrentCourses,
  ImportPreview,
  ImportPreviewRow,
  PlanCheckResult,
  PlanCourse,
  PlanOptions,
  ReviewCase,
  SavedPlan,
  SignInRequest,
  SourceText,
  StudentProfileExtras,
} from '../extensions';
import { MOCK_ADVISOR, MOCK_ADVISOR_STUDENTS, MOCK_STUDENTS } from './data';
import { currentMockStudent, delay, mockState, sessionsOfCurrentStudent, setAccount } from './state';

function requireRole(role: 'student' | 'advisor'): AuthAccount {
  const account = mockState.account;
  if (!account || account.role !== role) throw new ApiError(401, 'UNAUTHORIZED', 'Sign in first');
  return account;
}

function stripPrivate(c: AdvisorCaseDetail): ReviewCase {
  // The student never receives the advisor's private note.
  const copy: Partial<AdvisorCaseDetail> = structuredClone(c);
  delete copy.private_note;
  return copy as ReviewCase;
}

function findCase(caseId: string): AdvisorCaseDetail {
  const found = mockState.cases.find((c) => c.case_id === caseId);
  if (!found) throw new ApiError(404, 'CASE_NOT_FOUND', 'Case not found');
  return found;
}

// ------------------------------------------------------------- auth

export async function signIn(req: SignInRequest): Promise<AuthAccount> {
  await delay(500);
  const id = req.account_id.trim().toUpperCase();
  if (!id || !req.password) throw new ApiError(422, 'VALIDATION_ERROR', 'ID and password are required');
  let account: AuthAccount | undefined;
  if (req.role === 'advisor' && id === MOCK_ADVISOR.account_id) account = MOCK_ADVISOR;
  if (req.role === 'student') account = MOCK_STUDENTS[id]?.account;
  if (!account) throw new ApiError(401, 'INVALID_CREDENTIALS', 'ID or password is not correct');
  setAccount(structuredClone(account));
  return structuredClone(account);
}

export async function signOut(): Promise<void> {
  setAccount(null);
}

export function getCurrentAccount(): AuthAccount | null {
  return mockState.account ? structuredClone(mockState.account) : null;
}

// ------------------------------------------------------------- student data

export async function getProfileExtras(): Promise<StudentProfileExtras> {
  await delay(150);
  return structuredClone(currentMockStudent().extras);
}

export async function getCourseHistory(): Promise<CourseHistoryTerm[]> {
  await delay(250);
  return structuredClone(currentMockStudent().history);
}

// ------------------------------------------------------------- import

const KNOWN_CODES: Record<string, string> = {
  CSE141: 'Computing Fundamentals',
  CSE121: 'Structured Programming',
  CSE142: 'Digital Logic Design',
  PHM111: 'Calculus I',
  PHM112: 'Calculus II',
  PHM121: 'Linear Algebra',
  HUM121: 'Technical Writing',
  HUM122: 'Society & Ethics',
  MEC111: 'Engineering Drawing',
  PHM151: 'Physics I',
};
const GRADE = /\b(A\+|A-|A|B\+|B-|B|C\+|C-|C|D\+|D|F|P|W)(?=\s|$|,|;)/;
const TERM = /\b(Fall|Spring|Summer)\s+(20\d\d)\b/i;

export async function previewImport(text: string): Promise<ImportPreview> {
  await delay(700);
  const rows: ImportPreviewRow[] = [];
  const seen = new Set<string>();
  let term: string | null = null;
  const terms = new Set<string>();
  text.split(/\r?\n/).forEach((raw, i) => {
    const t = raw.match(TERM);
    if (t) {
      term = `${t[1][0].toUpperCase()}${t[1].slice(1).toLowerCase()} ${t[2]}`;
      terms.add(term);
    }
    const code = raw.toUpperCase().match(/\b([A-Z]{3})\s?(\d{3})\b/);
    if (!code) return;
    const normalized = `${code[1]}${code[2]}`;
    const grade = raw.slice((code.index ?? 0) + code[0].length).match(GRADE)?.[1] ?? null;
    const credits = raw.match(/\b([1-4])\s*(cr|credits?|ساعات?)\b/i);
    const issue = seen.has(normalized) ? 'DUPLICATE' : !KNOWN_CODES[normalized] ? 'UNKNOWN_CODE' : !grade ? 'MISSING_GRADE' : null;
    seen.add(normalized);
    rows.push({
      line: i + 1,
      code: normalized,
      name: KNOWN_CODES[normalized] ?? null,
      term,
      grade,
      credits: credits ? Number(credits[1]) : KNOWN_CODES[normalized] ? 3 : null,
      issue,
    });
  });
  if (!rows.length) throw new ApiError(422, 'IMPORT_NOTHING_FOUND', 'No course codes were found in the pasted text');
  for (const r of rows) r.severity = r.issue === 'MISSING_GRADE' ? 'info' : r.issue ? 'warning' : null;
  const s = currentMockStudent();
  return {
    rows,
    terms_found: terms.size,
    issues_count: rows.filter((r) => r.issue && r.issue !== 'MISSING_GRADE').length,
    history_coverage: rows.some((r) => r.issue === 'UNKNOWN_CODE') ? 'PARTIAL' : 'COMPLETE',
    profile: {
      name: s.extras.display_name,
      name_ar: null,
      university_id: s.extras.university_id,
      plan: { bylaw: s.summary.regulation ?? '', program: s.summary.program ?? '', regulation: s.summary.regulation ?? '', program_code: s.summary.program ?? '' },
      level: s.extras.level,
      cumulative_gpa: s.extras.gpa,
      cumulative_gpa_hours: null,
      training_weeks_approved: null,
    },
    terms: [],
  };
}

/** Like the backend, confirm re-reads the same text instead of trusting the preview. */
export async function confirmImport(text: string, _acceptMissingCourses = false): Promise<void> {
  const preview = await previewImport(text);
  await delay(600);
  const account = requireRole('student');
  const student = MOCK_STUDENTS[account.account_id];
  const passed = preview.rows.filter((r) => !r.issue && r.grade && !['F', 'W'].includes(r.grade));
  if (student && account.first_sign_in) {
    const codes = [...new Set([...student.summary.passed_courses, ...passed.map((r) => r.code)])].sort();
    const done = passed.reduce((sum, r) => sum + (r.credits ?? 0), student.summary.credits.completed ?? 0);
    student.summary.passed_courses = codes;
    student.summary.passed_courses_count = codes.length;
    student.summary.credits = { completed: done, required: 144, remaining: 144 - done };
    student.account.first_sign_in = false;
  }
  setAccount({ ...account, first_sign_in: false });
}

// ------------------------------------------------------------- review cases (student)

function mockSnapshot(s: ReturnType<typeof currentMockStudent>): ReviewCase['student'] {
  return {
    student_id: s.summary.student_id,
    university_id: s.extras.university_id,
    display_name: s.extras.display_name,
    first_name: s.extras.first_name,
    regulation: s.summary.regulation,
    program: s.summary.program,
    level: s.extras.level,
    gpa: s.extras.gpa,
    academic_standing: s.extras.academic_standing,
    credits_completed: s.summary.credits.completed,
    credits_required: s.summary.credits.required,
    credits_in_progress: s.extras.credits_in_progress,
  };
}

export async function createReviewCase(req: CreateReviewCaseRequest): Promise<ReviewCase> {
  await delay(900);
  requireRole('student');
  const s = currentMockStudent();
  // Like the backend: the case is copied from the stored turn, never from client text.
  const turn = sessionsOfCurrentStudent()
    .find((x) => x.session_id === req.session_id)
    ?.turns.find((t) => t.turn_index === req.turn_index);
  if (!turn) throw new ApiError(404, 'CHAT_SESSION_NOT_FOUND', 'Chat session not found');
  const key = `${req.session_id}:${req.turn_index}`;
  if (mockState.cases.some((c) => (c as AdvisorCaseDetail & { source?: string }).source === key)) {
    throw new ApiError(409, 'REVIEW_CASE_ALREADY_EXISTS', 'This answer was already sent');
  }
  const live = mockState.responses.get(key);
  const created: AdvisorCaseDetail = {
    case_id: `C-${String(mockState.nextCaseNumber++).padStart(4, '0')}`,
    status: 'SENT',
    created_at: new Date().toISOString(),
    opened_at: null,
    reviewed_at: null,
    student: mockSnapshot(s),
    issue: turn.user_message,
    review_reasons: live ? [...new Set(live.verdicts.flatMap((v) => v.uncertainty ?? []))] : [],
    assistant_answer: turn.assistant_answer,
    answer_language: live?.language ?? null,
    results: live ? live.verdicts.map((v) => ({ kind: v.kind, headline: v.headline })) : [],
    citations: live ? live.verdicts.flatMap((v) => v.citations) : [],
    student_note: req.student_note,
    advisor_reply: null,
    private_note: '',
  };
  mockState.cases.unshift(Object.assign(created, { source: key }));
  return stripPrivate(created);
}

export async function askAdvisor(req: AskAdvisorRequest): Promise<ReviewCase> {
  await delay(600);
  requireRole('student');
  const s = currentMockStudent();
  if (req.include_plan && req.plan_course_codes && !sameCodes(req.plan_course_codes, mockSavedPlan)) throw new ApiError(409, 'PLAN_CHANGED', 'The plan changed');
  if (req.include_plan && !mockSavedPlan.length) throw new ApiError(409, 'PLAN_NOT_SAVED', 'No saved plan');
  const checked = req.include_plan ? await checkPlan(mockSavedPlan) : null;
  const created: AdvisorCaseDetail = {
    case_id: `C-${String(mockState.nextCaseNumber++).padStart(4, '0')}`,
    status: 'SENT',
    created_at: new Date().toISOString(),
    opened_at: null,
    reviewed_at: null,
    student: mockSnapshot(s),
    issue: req.question,
    review_reasons: [],
    assistant_answer: '',
    answer_language: null,
    results: [],
    citations: [],
    student_note: null,
    advisor_reply: null,
    private_note: '',
    kind: 'QUESTION',
    plan: checked && {
      checked_at: new Date().toISOString(),
      status: checked.status,
      total_credit_hours: checked.load.total_credit_hours,
      max_credit_hours: checked.load.max_credit_hours,
      courses: checked.courses,
    },
  };
  mockState.cases.unshift(created);
  return stripPrivate(created);
}

export async function getSourceText(ref: Record<string, string | number | null | undefined>): Promise<SourceText> {
  await delay(200);
  return { source_id: String(ref.source_id ?? ''), title: null, page: ref.page ?? null, kind: null, text: null };
}

export async function listMyReviewCases(): Promise<ReviewCase[]> {
  await delay(200);
  const id = currentMockStudent().summary.student_id;
  return mockState.cases.filter((c) => c.student.student_id === id).map(stripPrivate);
}

// ------------------------------------------------------------- advisor

export async function listAdvisorCases(): Promise<AdvisorCaseDetail[]> {
  await delay(250);
  requireRole('advisor');
  return mockState.cases.map((c) => structuredClone(c));
}

export async function getAdvisorCase(caseId: string): Promise<AdvisorCaseDetail> {
  await delay(250);
  requireRole('advisor');
  const c = findCase(caseId);
  if (c.status === 'SENT') {
    c.status = 'IN_REVIEW';
    c.opened_at = new Date().toISOString();
  }
  return structuredClone(c);
}

export async function setCaseReviewed(caseId: string, reviewed: boolean): Promise<AdvisorCaseDetail> {
  await delay(300);
  requireRole('advisor');
  const c = findCase(caseId);
  c.status = reviewed ? 'REVIEWED' : 'IN_REVIEW';
  c.reviewed_at = reviewed ? new Date().toISOString() : null;
  return structuredClone(c);
}

export async function replyToCase(caseId: string, text: string): Promise<AdvisorCaseDetail> {
  await delay(500);
  const advisor = requireRole('advisor');
  if (!text.trim()) throw new ApiError(422, 'VALIDATION_ERROR', 'Reply is empty');
  const c = findCase(caseId);
  const r = { text: text.trim(), sent_at: new Date().toISOString(), advisor_name: advisor.display_name };
  if ((c.advisor_replies?.length ?? 0) >= 20) throw new ApiError(409, 'REVIEW_CASE_REPLY_LIMIT', 'Too many replies');
  c.advisor_replies = [...(c.advisor_replies ?? (c.advisor_reply ? [c.advisor_reply] : [])), r];
  c.advisor_reply = r;
  return structuredClone(c);
}

export async function savePrivateNote(caseId: string, note: string): Promise<void> {
  await delay(250);
  requireRole('advisor');
  findCase(caseId).private_note = note;
}

export async function listAdvisorStudents(): Promise<AdvisorStudentItem[]> {
  await delay(250);
  requireRole('advisor');
  return MOCK_ADVISOR_STUDENTS.map((s) => ({
    ...structuredClone(s),
    open_cases: mockState.cases.filter((c) => c.student.student_id === s.student_id && c.status !== 'REVIEWED').length,
  }));
}

export async function getAdvisorStudent(studentId: string): Promise<AdvisorStudentDetail> {
  const all = await listAdvisorStudents();
  const student = all.find((s) => s.student_id === studentId);
  if (!student) throw new ApiError(404, 'STUDENT_NOT_FOUND', 'Student record not found.');
  return { student, cases: mockState.cases.filter((c) => c.student.student_id === studentId).map((c) => structuredClone(c)), courses: null };
}

// ------------------------------------------------------------- plan board

const PLAN_NOTICE = 'These results come from the modeled academic data. They are not a registration approval. Please confirm your plan with your academic advisor.';
const MOCK_PLAN: PlanCourse[] = [
  { code: 'CSE241', name: 'Data Structures', credit_hours: 3, status: 'ELIGIBLE', requires_human_review: false, missing: [] },
  { code: 'CSE231', name: 'Computer Organization', credit_hours: 3, status: 'ELIGIBLE', requires_human_review: false, missing: [] },
  { code: 'PHM113', name: 'Differential Equations', credit_hours: 3, status: 'ELIGIBLE', requires_human_review: false, missing: [] },
  { code: 'ECE111', name: 'Electric Circuits', credit_hours: 3, status: 'ELIGIBLE', requires_human_review: false, missing: [] },
  { code: 'HUM211', name: 'Engineering Economics', credit_hours: 2, status: 'ELIGIBLE', requires_human_review: false, missing: [] },
  { code: 'CSE261', name: 'Probability and Statistics', credit_hours: 3, status: 'HUMAN_REVIEW_REQUIRED', requires_human_review: true, missing: [] },
  { code: 'CSE341', name: 'Operating Systems', credit_hours: 3, status: 'NOT_ELIGIBLE', requires_human_review: false, missing: ['CSE241'] },
  { code: 'CSE342', name: 'Database Systems', credit_hours: 3, status: 'NOT_ELIGIBLE', requires_human_review: false, missing: ['CSE241', 'CSE231'] },
];

let mockCurrent: string[] = [];
let mockSavedPlan: string[] = [];

export async function getSavedPlan(): Promise<SavedPlan> {
  await delay(100);
  requireRole('student');
  return { course_codes: [...mockSavedPlan] };
}

const sameCodes = (a: string[], b: string[]) => [...a].sort().join() === [...b].sort().join();

export async function savePlan(courseCodes: string[], base: string[], _options: { token?: string | null; keepalive?: boolean } = {}): Promise<SavedPlan> {
  await delay(150);
  if (!sameCodes(base, mockSavedPlan) && !sameCodes(courseCodes, mockSavedPlan)) throw new ApiError(409, 'PLAN_CHANGED', 'The plan changed');
  mockSavedPlan = [...courseCodes];
  return { course_codes: [...mockSavedPlan] };
}

export async function getCurrentCourses(): Promise<CurrentCourses> {
  await delay(150);
  requireRole('student');
  const found = MOCK_PLAN.filter((c) => mockCurrent.includes(c.code));
  return { courses: found.map((c) => ({ code: c.code, name: c.name, credits: c.credit_hours })) };
}

export async function setCurrentCourses(courseCodes: string[], base: string[]): Promise<CurrentCourses> {
  if (!sameCodes(base, mockCurrent) && !sameCodes(courseCodes, mockCurrent)) throw new ApiError(409, 'CURRENT_COURSES_CHANGED', 'The list changed');
  mockCurrent = [...courseCodes];
  return getCurrentCourses();
}

/** Like the backend: a course whose missing prerequisites are all being taken now is conditional. */
function mockPlan(): PlanCourse[] {
  return MOCK_PLAN.filter((c) => !mockCurrent.includes(c.code)).map((c) =>
    c.missing.length && c.missing.every((m) => mockCurrent.includes(m))
      ? { ...c, status: 'CONDITIONAL', if_passed: c.missing }
      : c,
  );
}

export async function getPlanOptions(): Promise<PlanOptions> {
  await delay(300);
  requireRole('student');
  return { regulation: 'R23', program: 'CAIE', max_courses: 8, authoritative: false, notice: PLAN_NOTICE, courses: structuredClone(mockPlan()) };
}

export async function checkPlan(courseCodes: string[]): Promise<PlanCheckResult> {
  await delay(500);
  requireRole('student');
  const courses = courseCodes.map((code) => mockPlan().find((c) => c.code === code));
  if (!courseCodes.length || courses.some((c) => !c) || new Set(courseCodes).size !== courseCodes.length) {
    throw new ApiError(422, 'PLAN_COURSES_INVALID', 'Unknown or repeated course');
  }
  const list = courses as PlanCourse[];
  const hours = list.reduce((a, c) => a + (c.credit_hours ?? 0), 0);
  const blocked = list.some((c) => c.status === 'NOT_ELIGIBLE');
  const review = list.some((c) => c.requires_human_review) || hours > 21;
  return {
    status: blocked ? 'INVALID' : review ? 'HUMAN_REVIEW_REQUIRED' : 'VALID',
    authoritative: false,
    requires_human_review: review,
    load: { status: hours > 21 ? 'HUMAN_REVIEW_REQUIRED' : 'VALID', total_credit_hours: hours, course_count: list.length, max_credit_hours: 21, max_course_count: null },
    courses: structuredClone(list),
    reasons: [],
    notice: PLAN_NOTICE,
  };
}

// Mock mode shows the design samples in src/data/mock for these two screens,
// so the calls below exist only to keep the mock and real APIs the same shape.
export async function getDegreeProgress(): Promise<DegreeProgress> {
  await delay(200);
  requireRole('student');
  throw new ApiError(404, 'STUDENT_RECORD_NOT_FOUND', 'Mock mode uses the design sample');
}

export async function getAssignedAdvisor(): Promise<AssignedAdvisor> {
  await delay(150);
  requireRole('student');
  return { display_name: MOCK_ADVISOR.display_name };
}
