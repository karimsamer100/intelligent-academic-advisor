/**
 * Backend contract types. These mirror the FastAPI schemas exactly
 * (backend/app/schemas/chat.py, student.py, common.py and
 * backend/app/orchestration/verdicts.py) and FRONTEND_API_HANDOFF.md.
 *
 * Do not add fields here that the backend does not return. Auth, import,
 * profile, history and review-case contracts live in ./extensions.ts.
 */

// ---------------------------------------------------------------- chat

/** Body of POST /chat. Only these fields: any extra field gives 422. */
export interface ChatRequest {
  message: string;
  /** Omit to start a new session; reuse the returned id for follow-ups. */
  session_id?: string;
  /** Client-made id of this send: sending it again returns the same answer. */
  request_id?: string;
}

/** What an answer was based on, fixed at the time it was given. */
export interface AnswerReceipt {
  answered_at: string;
  record_date?: string | null;
  data_version?: string | null;
}

export type ChatLanguage = 'ENGLISH' | 'ARABIC' | 'EGYPTIAN_ARABIC' | 'MIXED';
export type TurnStatus = 'completed' | 'failed';
export type GroundingStatus = 'NO_TRUSTED_FACTS' | 'GROUNDED' | 'SAFE_FALLBACK';

export type RenderedVerdictKind =
  | 'ELIGIBLE'
  | 'INELIGIBLE'
  | 'CONDITIONAL'
  | 'INDETERMINATE'
  | 'REQUIRES_HUMAN_REVIEW'
  | 'UNSUPPORTED'
  | 'COURSE_INFORMATION'
  | 'REQUIREMENTS_SATISFIED'
  | 'REQUIREMENTS_NOT_SATISFIED'
  | 'DOCUMENTARY_EVIDENCE'
  | 'UNAVAILABLE'
  | 'BASKET_VALID'
  | 'BASKET_INVALID'
  | 'HOUR_LIMIT';

export type VerdictSourceTool =
  | 'check_course_eligibility'
  | 'get_course_information'
  | 'degree_audit'
  | 'search_official_documents'
  | 'check_semester_basket'
  | 'get_hour_limit';

export interface RenderedCitation {
  source_id: string;
  page?: number | string | null;
  rule_id?: string | null;
  chunk_id?: string | null;
  approval_status?: string | null;
  verification_status?: string | null;
}

export interface RenderedVerdict {
  call_id: string;
  source_tool: VerdictSourceTool;
  kind: RenderedVerdictKind;
  course_code?: string | null;
  course_name?: string | null;
  requirement_ids?: string[];
  academic_decision?: string | null;
  academic_status?: string | null;
  headline: string;
  lead?: string | null;
  details: string[];
  source_basis: 'PLANNING' | 'RAG';
  source_label: string;
  authoritative?: boolean | null;
  approval_status?: string | null;
  verification_status?: string | null;
  requires_human_review?: boolean | null;
  coverage?: Record<string, string>;
  uncertainty?: string[];
  citations: RenderedCitation[];
  /** Courses still to be passed, from the Planning Engine. */
  courses_to_pass?: string[];
}

/** Response of POST /chat. */
export interface ChatResponse {
  session_id: string;
  turn_index: number;
  turn_status: TurnStatus;
  /** The only text shown in the bubble. Never rewritten on the frontend. */
  answer: string;
  language: ChatLanguage;
  requires_human_review: boolean;
  verdicts: RenderedVerdict[];
  grounding_status: GroundingStatus;
  receipt?: AnswerReceipt | null;
  /** Debug only (document turns). Ignored by the UI. */
  rag_summary?: Record<string, unknown> | null;
  /** Debug only (composition fell back). Ignored by the UI. */
  composition_fallback_reason?: string | null;
}

/** One item of GET /chat/sessions. Dates are ISO-8601 strings. */
export interface SessionSummaryItem {
  session_id: string;
  title: string;
  turn_count: number;
  created_at: string;
  updated_at: string;
  last_message_preview: string;
}

export interface SessionListResponse {
  sessions: SessionSummaryItem[];
}

/** One stored turn of GET /chat/sessions/{id}. Turns stored before 2026-12-22 have no verdicts. */
export interface SessionTurnItem {
  turn_index: number;
  user_message: string;
  assistant_answer: string;
  created_at: string;
  requires_human_review: boolean;
  authoritative: boolean;
  response_mode: string;
  composition_status: string | null;
  tools_used: string[];
  citations: Array<Record<string, unknown>>;
  provenance_attached: boolean;
  language?: ChatLanguage | null;
  grounding_status?: string | null;
  verdicts?: RenderedVerdict[];
  receipt?: AnswerReceipt | null;
}

export interface SessionDetailResponse {
  session_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  turns: SessionTurnItem[];
}

// ---------------------------------------------------------------- student

/** Any number can be null (e.g. Regulation 2018 students): show "—", never 0. */
export interface CreditsSummary {
  completed: number | null;
  required: number | null;
  remaining: number | null;
}

export interface DegreeAuditSummary {
  status: string | null;
  satisfied_requirements_count: number | null;
  total_requirements_count: number | null;
  requirement_set_status: string | null;
}

/** Response of GET /student/summary. */
export interface StudentSummaryResponse {
  student_id: string;
  regulation: string;
  program: string;
  passed_courses_count: number;
  passed_courses: string[];
  current_courses: string[];
  credits: CreditsSummary;
  degree_audit: DegreeAuditSummary;
  authoritative: false;
  requires_human_review: boolean;
  /** Always shown, small, under the summary. */
  notice: string;
}

// ---------------------------------------------------------------- health

export interface HealthResponse {
  status: 'ok';
  service: string;
  version: string;
  environment: string;
}

// ---------------------------------------------------------------- errors

/** Error codes listed in the handoff, plus the generic ones the API can return. */
export type KnownErrorCode =
  | 'CHAT_IDENTITY_UNAVAILABLE' // 403
  | 'CHAT_SESSION_NOT_FOUND' // 404
  | 'CHAT_SESSION_BUSY' // 409
  | 'CHAT_SESSION_TURN_LIMIT' // 409
  | 'VALIDATION_ERROR' // 422
  | 'CHAT_NOT_AVAILABLE' // 403
  | 'CHAT_STORAGE_UNAVAILABLE' // 503
  | 'STUDENT_NOT_FOUND' // 404 (GET /student/summary)
  | 'STUDENT_DATA_UNAVAILABLE' // 503: the record store failed, not a missing student
  | 'ACADEMIC_DATA_UNAVAILABLE' // 503
  | 'PLAN_DATA_UNAVAILABLE' // 503
  | 'REVIEW_CASE_REPLY_LIMIT' // 409
  | 'PLAN_CHANGED' // 409: the saved plan is not the one the page started from
  | 'CURRENT_COURSES_CHANGED' // 409
  | 'RECORD_WOULD_LOSE_COURSES' // 409: a shorter paste needs accept_missing_courses
  | 'REQUEST_ID_REUSED' // 409
  | 'NO_ADVISOR_ASSIGNED' // 409 (POST /cases: the student has no advisor yet)
  | 'DATABASE_UNAVAILABLE' // 503
  | 'INTERNAL_SERVER_ERROR'; // 500

/** Raised by the client only (never sent by the backend). */
export type ClientErrorCode = 'TIMEOUT' | 'NETWORK_ERROR' | 'BAD_RESPONSE';

export type ErrorCode = KnownErrorCode | ClientErrorCode | (string & {});

export interface ErrorBody {
  code: string;
  message: string;
  details?: unknown;
}

/** The one error shape every endpoint uses. */
export interface ErrorResponse {
  error: ErrorBody;
}
