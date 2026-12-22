/**
 * Real-mode implementation of the extension endpoints (docs/backend-api-handoff.md).
 * Every call carries the bearer token from ./client.ts.
 */
import { request, setToken } from './client';
import type {
  AdvisorCaseDetail,
  AdvisorStudentItem,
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
  SignInRequest,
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
    try {
      await request<void>('/auth/sign-out', { method: 'POST' });
    } catch {
      /* stateless on the server: dropping the token below is what signs out */
    } finally {
      setToken(null);
      storeAccount(null);
    }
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
    const account = await request<AuthAccount>('/auth/me');
    storeAccount(account);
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
  confirmImport: (text: string) => request<void>('/student/record/confirm', { method: 'POST', body: { text } }),

  getPlanOptions: () => request<PlanOptions>('/student/plan/options'),
  getCurrentCourses: () => request<CurrentCourses>('/student/current-courses'),
  setCurrentCourses: (courseCodes: string[]) =>
    request<CurrentCourses>('/student/current-courses', { method: 'PUT', body: { course_codes: courseCodes } }),
  getDegreeProgress: () => request<DegreeProgress>('/student/degree-progress'),
  getAssignedAdvisor: () => request<AssignedAdvisor>('/student/advisor'),
  checkPlan: (courseCodes: string[]) =>
    request<PlanCheckResult>('/student/plan/check', { method: 'POST', body: { course_codes: courseCodes } }),

  createReviewCase(req: CreateReviewCaseRequest): Promise<ReviewCase> {
    const body: CreateReviewCaseRequest = { session_id: req.session_id, turn_index: req.turn_index, student_note: req.student_note };
    return request<ReviewCase>('/cases', { method: 'POST', body });
  },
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
    request<{ student: AdvisorStudentItem; cases: AdvisorCaseDetail[] }>(`/advisor/students/${enc(studentId)}`),
};
