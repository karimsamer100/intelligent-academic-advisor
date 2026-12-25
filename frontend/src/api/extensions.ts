/**
 * Contracts for auth, the SIS record import, the student profile and history,
 * and advisor review cases (docs/backend-api-handoff.md, section 4).
 *
 * Real mode calls the backend (./realExtensions.ts); mock mode serves the same
 * shapes from ./mock/extensions.ts.
 */
import type { AnswerReceipt, ChatLanguage, RenderedCitation, RenderedVerdictKind } from './types';

// ------------------------------------------------------------- sign-in / roles
// POST /auth/sign-in returns a bearer token (AUTH_MODE=demo on the backend).

export type Role = 'student' | 'advisor';

export interface SignInRequest {
  role: Role;
  /** Student ID (e.g. 99P0001) or staff ID (e.g. ST-0217). */
  account_id: string;
  password: string;
}

export interface AuthAccount {
  role: Role;
  account_id: string;
  display_name: string;
  first_name: string;
  /** Students only: true until the record has been imported once. */
  first_sign_in: boolean;
}

// ------------------------------------------------------------- student profile
// GET /student/profile (404 until the first import). The SIS paste has no
// standing and no in-progress courses, so those two are always null in real mode.

export type AcademicStanding = 'NEW' | 'GOOD' | 'WARNING' | 'PROBATION';

export interface FieldTrainingProgress {
  status: 'LOCKED' | 'OPEN' | 'IN_PROGRESS' | 'DONE' | null;
  /** Earned credits needed before field training opens. */
  opens_at_credits: number | null;
  weeks_completed: number | null;
  weeks_required: number | null;
}

/** Why academic_standing is what it is: the bylaw rule and the GPA it read. */
export interface StandingReason {
  rule_id: string;
  cumulative_gpa: number;
  threshold: number;
  term: string;
}

/** SIS cumulative hours against the hours of the passed courses the server read. */
export interface CreditsCheck {
  sis_hours: number;
  counted_hours: number;
  matches: boolean;
}

/** GET/PUT /student/current-courses: what the student says they are taking now. */
export interface CurrentCourses {
  courses: Array<{ code: string; name: string | null; credits: number | null }>;
}

export interface StudentProfileExtras {
  display_name: string;
  display_name_ar?: string | null;
  first_name: string;
  /** University student number shown in the UI (not the backend binding id). */
  university_id: string;
  level: string | null;
  gpa: number | null;
  academic_standing: AcademicStanding | null;
  standing_reason?: StandingReason | null;
  credits_in_progress: number | null;
  credits_check?: CreditsCheck | null;
  /** PARTIAL: some rows of the import could not be read. */
  history_coverage?: 'COMPLETE' | 'PARTIAL' | null;
  field_training: FieldTrainingProgress;
}

// ------------------------------------------------------------- degree progress
// GET /student/degree-progress (from the confirmed import, no LLM).

export interface DegreeProgressCourse {
  code: string;
  name: string;
  credits: number | null;
  status: 'passed' | 'in_progress' | 'not_taken';
  grade: string | null;
}

export interface DegreeProgressGroup {
  id: 'required' | 'university_electives' | 'technical_electives' | 'other';
  unit: 'credits' | 'courses';
  required: number | null;
  earned: number;
  in_progress: number;
  requires_review: boolean;
  courses: DegreeProgressCourse[];
}

export interface DegreeProgress {
  regulation: string;
  program: string;
  groups: DegreeProgressGroup[];
  history_coverage: string | null;
  authoritative: false;
  requires_human_review: boolean;
}

/** GET /student/advisor. */
export interface AssignedAdvisor {
  display_name: string;
}

// ------------------------------------------------------------- course history
// GET /student/course-history, newest term first.

export type CourseAttemptStatus = 'PASSED' | 'FAILED' | 'IN_PROGRESS' | 'WITHDRAWN';

export interface CourseAttempt {
  code: string;
  name_en: string;
  name_ar: string;
  credits: number;
  /** Letter grade, `P`, or null when the grade sub-table was not pasted. */
  grade: string | null;
  status: CourseAttemptStatus;
  /** Earlier attempts of the same course (e.g. an F before the pass). */
  attempts?: Array<{ term: string; grade: string; status: 'PASSED' | 'FAILED' | 'WITHDRAWN' }>;
}

export interface CourseHistoryTerm {
  term_id: string;
  label_en: string;
  label_ar: string;
  term_gpa: number | null;
  courses: CourseAttempt[];
}

// ------------------------------------------------------------- import record
// POST /student/record/preview then /student/record/confirm with the same text.

export type ImportIssue =
  | 'UNKNOWN_CODE'
  | 'DUPLICATE'
  | 'BYLAW_MISMATCH'
  | 'MALFORMED_ROW'
  | 'ORPHAN_ATTEMPT'
  | 'UNKNOWN_GRADE'
  /** Info only: the row has no grade sub-table and is still imported. */
  | 'MISSING_GRADE';

export interface ImportPreviewRow {
  line: number;
  code: string;
  name: string | null;
  term: string | null;
  grade: string | null;
  credits: number | null;
  issue: ImportIssue | null;
  severity?: 'info' | 'warning' | 'error' | null;
  attempts_count?: number;
  /** True when this row makes the rest of the history uncertain. */
  blocks_answers?: boolean;
}

export interface ImportProfile {
  name: string | null;
  name_ar: string | null;
  university_id: string;
  plan: { bylaw: string; program: string; regulation: string; program_code: string };
  level: string | null;
  cumulative_gpa: number | null;
  cumulative_gpa_hours: number | null;
  training_weeks_approved: number | null;
}

export interface ImportTerm {
  term: string;
  study_year: string;
  level: string;
  term_gpa: number;
  term_hours: number;
  cumulative_gpa: number;
  passed_hours: number;
}

export interface ImportPreview {
  rows: ImportPreviewRow[];
  terms_found: number;
  /** Rows with an issue, not counting info-only MISSING_GRADE. */
  issues_count: number;
  history_coverage: 'COMPLETE' | 'PARTIAL';
  credits_check?: CreditsCheck | null;
  /** Courses of the saved record that this text no longer has. */
  missing_courses?: Array<{ code: string; name: string | null }>;
  profile: ImportProfile;
  terms: ImportTerm[];
}

// ------------------------------------------------------------- advisor review cases
// A case carries ONE flagged reply, copied server-side from the stored chat turn,
// never the conversation.

export type ReviewCaseStatus = 'SENT' | 'IN_REVIEW' | 'REVIEWED';

export interface CaseStudentSnapshot {
  student_id: string;
  university_id: string;
  display_name: string;
  display_name_ar?: string | null;
  first_name: string;
  regulation: string | null;
  program: string | null;
  level: string | null;
  gpa: number | null;
  academic_standing: AcademicStanding | null;
  standing_reason?: StandingReason | null;
  credits_completed: number | null;
  credits_required: number | null;
  credits_in_progress: number | null;
}

export interface CaseResultItem {
  kind: RenderedVerdictKind;
  /** Copied verbatim from the verdict headline. */
  headline: string;
}

export interface ReviewCase {
  case_id: string;
  status: ReviewCaseStatus;
  created_at: string;
  opened_at: string | null;
  reviewed_at: string | null;
  student: CaseStudentSnapshot;
  /** The student's question, verbatim. */
  issue: string;
  /** Why it needs review: verbatim uncertainty lines from the verdicts, if any. */
  review_reasons: string[];
  /** The assistant's answer, verbatim. */
  assistant_answer: string;
  answer_language: ChatLanguage | null;
  results: CaseResultItem[];
  citations: RenderedCitation[];
  student_note: string | null;
  /** The latest advisor reply (kept for older clients). */
  advisor_reply: AdvisorReply | null;
  /** Every advisor reply, oldest first. Older servers may omit it. */
  advisor_replies?: AdvisorReply[];
  /** QUESTION: written straight to the advisor, so assistant_answer is empty. */
  kind?: 'ANSWER' | 'QUESTION';
  receipt?: AnswerReceipt | null;
  plan?: CasePlan | null;
}

/** The student's saved plan as the server checked it when it was sent. */
export interface CasePlan {
  checked_at: string;
  status: string;
  total_credit_hours: number | null;
  max_credit_hours: number | null;
  max_course_count?: number | null;
  courses: PlanCourse[];
}

/** POST /cases/question. The server attaches the saved plan itself. */
export interface AskAdvisorRequest {
  question: string;
  include_plan: boolean;
  /** The plan the student saw: the server refuses (409 PLAN_CHANGED) when it is another one now. */
  plan_course_codes?: string[];
  /** A UUID that stays the same when the same question is sent again. */
  request_id?: string;
}

/** GET /sources/text: `text` is null when the original is not stored. */
export interface SourceText {
  source_id: string | null;
  title: string | null;
  page: number | string | null;
  kind: 'RULE' | 'DOCUMENT' | null;
  text: string | null;
  course_code?: string | null;
  /** True: a readable summary of a stored rule, not words quoted from the document. */
  is_summary?: boolean;
}

/** GET/PUT /student/plan. */
export interface SavedPlan {
  course_codes: string[];
}

export interface AdvisorReply { text: string; sent_at: string; advisor_name: string }


/**
 * What the student sends: which answer to flag and an optional note. The server
 * copies the question, answer, results and citations from that stored turn.
 */
export interface CreateReviewCaseRequest {
  session_id: string;
  turn_index: number;
  student_note: string | null;
}

export interface AdvisorStudentItem extends CaseStudentSnapshot {
  open_cases: number;
}

/** GET /advisor/students/{id}. `courses` is null before the first import. */
export interface AdvisorStudentDetail {
  student: AdvisorStudentItem;
  cases: AdvisorCaseDetail[];
  courses?: {
    record_date: string;
    history_coverage: string | null;
    current: CurrentCourses['courses'];
    terms: CourseHistoryTerm[];
  } | null;
}

export interface AdvisorCaseDetail extends ReviewCase {
  /** Visible to the advisor only. */
  private_note: string;
}

// ------------------------------------------------------------- next-term plan board
// GET /student/plan/options and POST /student/plan/check. Eligibility is decided by
// the backend's deterministic Planning Engine; the UI only shows it.

/** e.g. ELIGIBLE, NOT_ELIGIBLE, HUMAN_REVIEW_REQUIRED, CONDITIONAL, UNSUPPORTED. */
export type PlanCourseStatus = string;

export interface PlanCourse {
  code: string;
  name: string | null;
  credit_hours: number | null;
  status: PlanCourseStatus;
  requires_human_review: boolean;
  /** Course codes still missing (prerequisites not passed). */
  missing: string[];
  /** Those of `missing` that may be taken in the same term instead. */
  with_same_term?: string[];
  /** CONDITIONAL only: courses being taken now that must be passed first. */
  if_passed?: string[];
  /** Passed hours the course needs, while the student has fewer (`has_hours`). */
  needs_hours?: number | null;
  has_hours?: number | null;
  /** Why, as backend reason codes. */
  reasons?: string[];
  /** Later courses that need this one passed first (plan options only). */
  opens?: string[];
}

export interface PlanOptions {
  regulation: string;
  program: string;
  /** Most courses one check accepts. */
  max_courses: number;
  authoritative: false;
  notice: string;
  courses: PlanCourse[];
}

export interface PlanCheckResult {
  /** e.g. VALID, INVALID, HUMAN_REVIEW_REQUIRED. */
  status: string;
  authoritative: false;
  requires_human_review: boolean;
  load: {
    status: string;
    total_credit_hours: number | null;
    course_count: number;
    max_credit_hours: number | null;
    max_course_count: number | null;
  };
  courses: PlanCourse[];
  reasons: string[];
  notice: string;
}
