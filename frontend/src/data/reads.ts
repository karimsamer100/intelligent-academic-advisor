/**
 * Read hooks. Each one wraps the exact api/ext call a page made before the
 * redesign, with no behaviour change. Pages and layouts import these, never `api`/`ext`.
 */
import { api, ext } from '../api';
import { useAsync } from '../hooks/useAsync';

export const useStudentSummary = () => useAsync(() => api.getStudentSummary());

export const useProfileExtras = () => useAsync(() => ext.getProfileExtras());

export const useSessions = (limit = 20) => useAsync(() => api.listSessions(limit).then((r) => r.sessions), [limit]);

/** GET /chat/sessions/{id}. Not a hook: ChatPage drives its own loading and redirect logic. */
export const getSession = (sessionId: string) => api.getSession(sessionId);

export const useCourseHistory = () => useAsync(() => ext.getCourseHistory());

export const usePlanOptions = () => useAsync(() => ext.getPlanOptions());

export const useCurrentCourses = () => useAsync(() => ext.getCurrentCourses());

export const useSavedPlan = () => useAsync(() => ext.getSavedPlan());

/** Not a hook: read again while settling a plan that changed on another device. */
export const getSavedPlan = () => ext.getSavedPlan();

/** Original text of one citation. Not a hook: the source dialog drives it. */
export const getSourceText = (ref: Record<string, string | number | null | undefined>) => ext.getSourceText(ref);

export const useMyCases = () => useAsync(() => ext.listMyReviewCases());

export const useAdvisorCases = () => useAsync(() => ext.listAdvisorCases());

export const useAdvisorCase = (caseId: string) => useAsync(() => ext.getAdvisorCase(caseId), [caseId]);

/** Not a hook: read again to see whether a reply whose answer was lost arrived. */
export const getAdvisorCase = (caseId: string) => ext.getAdvisorCase(caseId);

export const useAdvisorStudents = () => useAsync(() => ext.listAdvisorStudents());

export const useAdvisorStudent = (studentId: string) => useAsync(() => ext.getAdvisorStudent(studentId), [studentId]);

/** Test accounts on the sign-in screen. Goes away with real auth. */
export const sampleAccounts = ext.sampleAccounts;

/** GET /health. Used by the service-status dot in the student shell. */
export const getHealth = () => api.getHealth();
