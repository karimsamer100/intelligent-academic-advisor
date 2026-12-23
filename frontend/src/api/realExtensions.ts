/**
 * Real-mode implementation of the extension endpoints (docs/backend-api-handoff.md).
 * Every call carries the bearer token from ./client.ts.
 */
import { getToken, request, setToken } from './client';
import type {
  AdvisorCaseDetail,
  AdvisorStudentDetail,
  AdvisorStudentItem,
  AskAdvisorRequest,
  AuthAccount,
  CourseHistoryTerm,
  CreateReviewCaseRequest,
  CurrentCourses,
  ImportPreview,
  PlanCheckResult,
  DegreeProgress,
  AssignedAdvisor,
  PlanOptions,
  ReviewCase,
  SavedPlan,
  SignInRequest,
  SourceText,
  StudentProfileExtras,
} from './extensions';

const ACCOUNT_KEY = 'aa.account.v1';

function storeAccount(account: AuthAccount | null): void {
  try {
    if (account) window.sessionStorage.setItem(ACCOUNT_KEY, JSON.stringify(account));
    else window.sessionStorage.removeItem(ACCOUNT_KEY);
  } catch {
    /* storage unavailable: the user signs in again after a reload */
  }
}

const enc = encodeURIComponent;

export const realExtensions = {
  async signIn(req: SignInRequest): Promise<AuthAccount> {
    const body: SignInRequest = { role: req.role, account_id: req.account_id.trim(), password: req.password };
    const res = await request<{ token: string; account: AuthAccount }>('/auth/sign-in', { method: 'POST', body });
    setToken(res.token);
    storeAccount(res.account);
    return res.account;
  },
  async signOut(): Promise<void> {
    // This browser forgets the account first; the server is told in the background,
    // so a slow server never keeps someone signed in on a shared computer.
    const token = getToken();
    setToken(null);
    storeAccount(null);
    if (token) void request<void>('/auth/sign-out', { method: 'POST', token, keepalive: true }).catch(() => undefined);
  },
  getCurrentAccount(): AuthAccount | null {
    try {
      const raw = window.sessionStorage.getItem(ACCOUNT_KEY);
      return raw ? (JSON.parse(raw) as AuthAccount) : null;
    } catch {
      return null;
    }
  },
  /** GET /auth/me: re-reads the account (e.g. first_sign_in after an import). */
  async fetchCurrentAccount(): Promise<AuthAccount> {
    const token = getToken();
    const account = await request<AuthAccount>('/auth/me');
    if (token === getToken()) storeAccount(account);
    return account;
  },
  forgetAccount(): void {
    setToken(null);
    storeAccount(null);
  },

  getProfileExtras: () => request<StudentProfileExtras>('/student/profile'),
  getCourseHistory: () => request<CourseHistoryTerm[]>('/student/course-history'),

  previewImport: (text: string) => request<ImportPreview>('/student/record/preview', { method: 'POST', body: { text } }),
  /** The server re-parses the same text; nothing from the preview is trusted. */
  confirmImport: (text: string, acceptMissingCourses = false) =>
    request<void>('/student/record/confirm', { method: 'POST', body: { text, ...(acceptMissingCourses ? { accept_missing_courses: true } : {}) } }),

  getPlanOptions: () => request<PlanOptions>('/student/plan/options'),
  getCurrentCourses: () => request<CurrentCourses>('/student/current-courses'),
  /** `base` is the list the page started from: the server refuses the save (409) when it changed since. */
  setCurrentCourses: (courseCodes: string[], base: string[]) =>
    request<CurrentCourses>('/student/current-courses', { method: 'PUT', body: { course_codes: courseCodes, base_course_codes: base } }),
  getSavedPlan: () => request<SavedPlan>('/student/plan'),
  savePlan: (courseCodes: string[], base: string[], options: { token?: string | null; keepalive?: boolean } = {}) =>
    request<SavedPlan>('/student/plan', { method: 'PUT', body: { course_codes: courseCodes, base_course_codes: base }, ...options }),
  getSourceText: (ref: Record<string, string | number | null | undefined>) => {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(ref)) if (v !== null && v !== undefined && v !== '') q.set(k, String(v));
    return request<SourceText>(`/sources/text?${q}`);
  },
  getDegreeProgress: () => request<DegreeProgress>('/student/degree-progress'),
  getAssignedAdvisor: () => request<AssignedAdvisor>('/student/advisor'),
  checkPlan: (courseCodes: string[]) =>
    request<PlanCheckResult>('/student/plan/check', { method: 'POST', body: { course_codes: courseCodes } }),

  createReviewCase(req: CreateReviewCaseRequest): Promise<ReviewCase> {
    const body: CreateReviewCaseRequest = { session_id: req.session_id, turn_index: req.turn_index, student_note: req.student_note };
    return request<ReviewCase>('/cases', { method: 'POST', body });
  },
  askAdvisor: (req: AskAdvisorRequest) => request<ReviewCase>('/cases/question', { method: 'POST', body: req }),
  listMyReviewCases: () => request<ReviewCase[]>('/cases/mine'),

  listAdvisorCases: () => request<AdvisorCaseDetail[]>('/advisor/cases'),
  getAdvisorCase: (caseId: string) => request<AdvisorCaseDetail>(`/advisor/cases/${enc(caseId)}`),
  setCaseReviewed: (caseId: string, reviewed: boolean) =>
    request<AdvisorCaseDetail>(`/advisor/cases/${enc(caseId)}/reviewed`, { method: 'POST', body: { reviewed } }),
  replyToCase: (caseId: string, text: string) =>
    request<AdvisorCaseDetail>(`/advisor/cases/${enc(caseId)}/reply`, { method: 'POST', body: { text } }),
  savePrivateNote: (caseId: string, note: string) =>
    request<void>(`/advisor/cases/${enc(caseId)}/note`, { method: 'PUT', body: { note } }),
  listAdvisorStudents: () => request<AdvisorStudentItem[]>('/advisor/students'),
  getAdvisorStudent: (studentId: string) =>
    request<AdvisorStudentDetail>(`/advisor/students/${enc(studentId)}`),
};
