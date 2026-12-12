/**
 * Data the designed screens need but the backend does not provide yet.
 *
 * Everything in this file is TODO(backend): there is no endpoint for it today,
 * so it is always served by the mock layer, in both modes. When the backend
 * adds an endpoint, move the type to ./types.ts and implement it in ./real.ts.
 * Nothing here is sent to the existing endpoints.
 */
import type { ChatLanguage, RenderedCitation, RenderedVerdictKind } from './types';

// ------------------------------------------------------------- sign-in / roles
// TODO(backend): authentication and roles. Today the backend binds the student
// from DEV_STUDENT_ID; the sign-in below only picks which UI to show.

export type Role = 'student' | 'advisor';

export interface SignInRequest {
  role: Role;
  /** Student ID (e.g. 2025-10473) or staff ID (e.g. ST-0217). */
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
// TODO(backend): GPA, standing, level, display name and field training are not
// in GET /student/summary yet.

export type AcademicStanding = 'NEW' | 'GOOD' | 'WARNING' | 'PROBATION';

export interface FieldTrainingProgress {
  status: 'LOCKED' | 'OPEN' | 'IN_PROGRESS' | 'DONE' | null;
  /** Earned credits needed before field training opens. */
  opens_at_credits: number | null;
  weeks_completed: number | null;
  weeks_required: number | null;
}

export interface StudentProfileExtras {
  display_name: string;
  first_name: string;
  /** University student number shown in the UI (not the backend binding id). */
  university_id: string;
  level: string | null;
  gpa: number | null;
  academic_standing: AcademicStanding | null;
  credits_in_progress: number | null;
  field_training: FieldTrainingProgress;
}

// ------------------------------------------------------------- course history
// TODO(backend): course history with grades per term.

export type CourseAttemptStatus = 'PASSED' | 'FAILED' | 'IN_PROGRESS' | 'WITHDRAWN';

export interface CourseAttempt {
  code: string;
  name_en: string;
  name_ar: string;
  credits: number;
  grade: string | null;
  status: CourseAttemptStatus;
}

export interface CourseHistoryTerm {
  term_id: string;
  label_en: string;
  label_ar: string;
  term_gpa: number | null;
  courses: CourseAttempt[];
}

// ------------------------------------------------------------- import record
// TODO(backend): import of the pasted university record.

export type ImportIssue = 'UNKNOWN_CODE' | 'MISSING_GRADE' | 'DUPLICATE';

export interface ImportPreviewRow {
  line: number;
  code: string;
  name: string | null;
  term: string | null;
  grade: string | null;
  credits: number | null;
  issue: ImportIssue | null;
}

export interface ImportPreview {
  rows: ImportPreviewRow[];
  terms_found: number;
  issues_count: number;
}

// ------------------------------------------------------------- advisor review cases
// TODO(backend): review cases. A case carries a short summary of ONE flagged
// reply, never the conversation.

export type ReviewCaseStatus = 'SENT' | 'IN_REVIEW' | 'REVIEWED';

export interface CaseStudentSnapshot {
  student_id: string;
  university_id: string;
  display_name: string;
  first_name: string;
  regulation: string | null;
  program: string | null;
  level: string | null;
  gpa: number | null;
  academic_standing: AcademicStanding | null;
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
  advisor_reply: { text: string; sent_at: string; advisor_name: string } | null;
}

/** What the student sends. The snapshot is filled in on the server side. */
export interface CreateReviewCaseRequest {
  issue: string;
  assistant_answer: string;
  answer_language: ChatLanguage | null;
  review_reasons: string[];
  results: CaseResultItem[];
  citations: RenderedCitation[];
  student_note: string | null;
}

export interface AdvisorStudentItem extends CaseStudentSnapshot {
  open_cases: number;
}

export interface AdvisorCaseDetail extends ReviewCase {
  /** Visible to the advisor only. */
  private_note: string;
}
