import { render } from '@testing-library/react';
import { MemoryRouter, useLocation, useNavigate, type NavigateFunction } from 'react-router-dom';
import { vi } from 'vitest';
import { App } from '../../App';
import { setToken } from '../../api/client';
import { AuthProvider } from '../../auth/AuthProvider';
import { I18nProvider } from '../../i18n/I18nProvider';
import { fakeServer, ok, type FakeServer } from './fakeServer';

export const STUDENT = { role: 'student', account_id: '99P0001', display_name: 'Test Alpha', first_name: 'Test', first_sign_in: false };
export const ADVISOR = { role: 'advisor', account_id: 'ST-0001', display_name: 'Demo Advisor', first_name: 'Demo', first_sign_in: false };

export const snapshot = (n: number) => ({
  student_id: `S-${n}`, university_id: `99P000${n}`, display_name: `Student ${n}`, display_name_ar: null, first_name: `Student${n}`,
  regulation: 'R23', program: 'CAIE', level: 'Junior', gpa: 3, academic_standing: 'GOOD', standing_reason: null,
  credits_completed: 60, credits_required: 144, credits_in_progress: null,
});

export const kase = (id: string, n = 1, over: Record<string, unknown> = {}) => ({
  case_id: id, status: 'IN_REVIEW', created_at: '2026-12-01T10:00:00Z', opened_at: null, reviewed_at: null, student: snapshot(n),
  issue: `Question ${id}`, review_reasons: [], assistant_answer: '', answer_language: null, results: [], citations: [], student_note: null,
  advisor_reply: null, advisor_replies: [], kind: 'QUESTION', receipt: null, plan: null, private_note: '', ...over,
});

export const reply = (text: string) => ({ text, sent_at: '2026-12-02T10:00:00Z', advisor_name: 'Demo Advisor' });

export const course = (code: string, over: Record<string, unknown> = {}) => ({
  code, name: `Course ${code}`, credit_hours: 3, status: 'ELIGIBLE', requires_human_review: false, missing: [], with_same_term: [], if_passed: [], reasons: [], opens: [], ...over,
});

export const SUMMARY = {
  student_id: 'S-1', regulation: 'R23', program: 'CAIE', passed_courses_count: 20, passed_courses: [] as string[], current_courses: [],
  credits: { completed: 60, required: 144, remaining: 84 },
  degree_audit: { status: null, satisfied_requirements_count: null, total_requirements_count: null, requirement_set_status: null },
  authoritative: false, requires_human_review: false, notice: 'This summary comes from the modeled academic data.',
};
export const PROFILE = {
  display_name: 'Test Alpha', display_name_ar: null, first_name: 'Test', university_id: '99P0001', level: 'Junior', gpa: 3.1, academic_standing: 'GOOD',
  standing_reason: null, credits_in_progress: null, credits_check: null, history_coverage: 'COMPLETE',
  field_training: { status: null, opens_at_credits: null, weeks_completed: 4, weeks_required: 8 },
};
export const PROGRESS = { regulation: 'R23', program: 'CAIE', groups: [] as unknown[], history_coverage: 'COMPLETE', authoritative: false, requires_human_review: false };

/** Everything a signed-in student or advisor page asks for, answered normally. */
export function normalServer(): FakeServer {
  const s = fakeServer();
  s.on('GET /health', ok({ status: 'ok' }));
  s.on('POST /auth/sign-out', { status: 204 });
  s.on('GET /student/summary', ok(SUMMARY));
  s.on('GET /student/profile', ok(PROFILE));
  s.on('GET /student/course-history', ok([]));
  s.on('GET /student/degree-progress', ok(PROGRESS));
  s.on('GET /student/advisor', ok({ display_name: 'Demo Advisor' }));
  s.on('GET /student/plan', ok({ course_codes: [] }));
  s.on('GET /student/current-courses', ok({ courses: [] }));
  s.on('GET /student/plan/options', ok({ regulation: 'R23', program: 'CAIE', max_courses: 8, authoritative: false, notice: '', courses: ['CSE246', 'CSE271', 'CSE281', 'CSE341'].map((c) => course(c)) }));
  s.on('GET /cases/mine', ok([]));
  s.on('GET /chat/sessions', ok({ sessions: [] }));
  s.on('GET /advisor/cases', ok([]));
  s.on('GET /advisor/students', ok([]));
  return s;
}

export const here = { path: '', go: (() => {}) as NavigateFunction };
function Where() {
  const l = useLocation();
  here.path = l.pathname + l.search;
  here.go = useNavigate();
  return null;
}

export function signInAs(server: FakeServer, account: typeof STUDENT, token = `token-${account.account_id}`) {
  setToken(token);
  window.sessionStorage.setItem('aa.account.v1', JSON.stringify(account));
  server.on('GET /auth/me', ok(account));
}

export function open(path: string, locale: 'en' | 'ar' = 'en') {
  window.localStorage.setItem('aa.locale', locale);
  window.matchMedia ??= ((query: string) => ({ matches: true, media: query, addEventListener: vi.fn(), removeEventListener: vi.fn() })) as unknown as typeof window.matchMedia;
  Element.prototype.scrollIntoView ??= () => {};
  // jsdom has <dialog> without its methods.
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; this.dispatchEvent(new Event('close')); };
  return render(
    <I18nProvider>
      <MemoryRouter initialEntries={[path]}>
        <AuthProvider>
          <Where />
          <App />
        </AuthProvider>
      </MemoryRouter>
    </I18nProvider>,
  );
}
