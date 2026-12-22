/**
 * Data the design shows but the backend does not provide yet. In real mode each
 * hook returns `{ data: undefined, unavailable: true }` and the screen renders its
 * designed empty/unavailable state. Design-matching sample data exists only when
 * mock mode, and lives in ./mock (never in src/api/mock).
 */
import { useMemo } from 'react';
import { ext, isApiError } from '../api';
import type { CaseStudentSnapshot, DegreeProgress, StandingReason } from '../api';
import { useAsync } from '../hooks/useAsync';
import { useI18n } from '../i18n/I18nProvider';
import type { MessageKey } from '../i18n/en';
import { isMock, mockData } from './mock';

export interface Unavailable<T> {
  data: T | undefined;
  unavailable: boolean;
  /** Real mode only: the backend call is still running. */
  loading?: boolean;
}

function gated<T>(sample: T | undefined): Unavailable<T> {
  return isMock && sample !== undefined ? { data: sample, unavailable: false } : { data: undefined, unavailable: true };
}

export interface DegreeCourse {
  code: string;
  name: string;
  /** passed (with grade), in progress this term, or not taken yet. */
  status: 'passed' | 'now' | 'no';
  grade: string | null;
}
export interface DegreeGroup {
  id: string;
  name: string;
  note: string;
  /** Unit of required/earned. Design samples count credit hours. */
  unit?: 'credits' | 'courses';
  /** null: no fixed target (courses outside the program catalog). */
  required: number | null;
  earned: number;
  inProgress: number;
  courses: DegreeCourse[];
}
export interface DegreeStep {
  title: string;
  text: string;
}
export interface DegreeRequirements {
  groups: DegreeGroup[];
  /** Next-step lines, e.g. "8 courses are open to you". */
  nextSteps: DegreeStep[];
}

export type RiskLevel = 'low' | 'medium' | 'high';
export interface AdvisorRisk {
  level: RiskLevel;
  reason: string;
}

export interface ThisTermCourse {
  code: string;
  name: string | null;
  credits: number | null;
}

export interface AdvisorLabel {
  name: string;
}

export interface PlanAttachment {
  term: string;
  lines: string[];
}

export interface ImportIdentityCheck {
  matches: boolean;
}


type T = ReturnType<typeof useI18n>['t'];

function fromBackend<V>(state: { data: V | undefined; loading: boolean; error: unknown }): Unavailable<V> {
  if (state.data !== undefined) return { data: state.data, unavailable: false };
  return { data: undefined, unavailable: !state.loading, loading: state.loading };
}

/** Group names, notes and next steps for GET /student/degree-progress. */
export function toDegreeRequirements(p: DegreeProgress, t: T, fmt: (n: number) => string): DegreeRequirements {
  const groups: DegreeGroup[] = p.groups.map((g) => ({
    id: g.id,
    name: t(`dp.g.${g.id}` as MessageKey),
    note: [t(`dp.g.${g.id}.note` as MessageKey), g.requires_review ? t('dp.g.review') : ''].filter(Boolean).join(' '),
    unit: g.unit,
    required: g.required,
    earned: g.earned,
    inProgress: g.in_progress,
    courses: g.courses.map((c) => ({ code: c.code, name: c.name, status: c.status === 'passed' ? 'passed' : c.status === 'in_progress' ? 'now' : 'no', grade: c.grade })),
  }));
  const nextSteps: DegreeStep[] = [];
  const req = p.groups.find((g) => g.id === 'required');
  if (req) {
    const left = req.courses.filter((c) => c.status !== 'passed').length;
    nextSteps.push(
      left
        ? { title: t('dp.n.reqT', { n: fmt(left) }), text: t('dp.n.reqP', { ch: fmt(Math.max(0, (req.required ?? 0) - req.earned)) }) }
        : { title: t('dp.n.reqDoneT'), text: t('dp.n.reqDoneP') },
    );
  }
  const asu = p.groups.find((g) => g.id === 'university_electives');
  if (asu && asu.required !== null && asu.required > asu.earned) {
    nextSteps.push({ title: t('dp.n.asuT', { n: fmt(asu.required - asu.earned) }), text: t('dp.n.teP', { n: fmt(asu.required) }) });
  }
  const te = p.groups.find((g) => g.id === 'technical_electives');
  if (te && te.required !== null) {
    const left = Math.max(0, te.required - te.earned);
    nextSteps.push({ title: t('dp.n.teT', { n: fmt(left) }), text: t('dp.n.teP', { n: fmt(te.required) }) });
  }
  if (p.requires_human_review) nextSteps.push({ title: t('dp.n.reviewT'), text: t('dp.n.reviewP') });
  return { groups, nextSteps };
}

export function useDegreeRequirements(locale: 'en' | 'ar'): Unavailable<DegreeRequirements> {
  const { t, fmtNumber } = useI18n();
  const state = useAsync(() => (isMock ? Promise.resolve(undefined) : ext.getDegreeProgress()));
  const mapped = useMemo(() => (state.data ? toDegreeRequirements(state.data, t, fmtNumber) : undefined), [state.data, t, fmtNumber]);
  if (isMock) return gated(mockData.degree?.[locale]);
  return fromBackend({ data: mapped, loading: state.loading, error: state.error });
}

function riskFrom(s: CaseStudentSnapshot, t: T, fmt: (n: number) => string): AdvisorRisk | undefined {
  if (s.academic_standing === 'WARNING' || s.academic_standing === 'PROBATION') {
    const r = s.standing_reason;
    return { level: 'high', reason: r ? t('risk.gpaUnder', { gpa: fmt(r.cumulative_gpa), line: fmt(r.threshold) }) : '' };
  }
  if (s.academic_standing === 'GOOD') return { level: 'low', reason: '' };
  return undefined;
}

/** Risk per student_id: the backend's academic standing (bylaw warning rule) in real mode. */
export function useAdvisorRisk(locale: 'en' | 'ar', students?: CaseStudentSnapshot[]): Unavailable<Record<string, AdvisorRisk>> {
  const { t, fmtNumber } = useI18n();
  const real = useMemo(() => {
    if (isMock || !students) return undefined;
    const out: Record<string, AdvisorRisk> = {};
    for (const s of students) {
      const r = riskFrom(s, t, (n) => fmtNumber(n, 2));
      if (r) out[s.student_id] = r;
    }
    return Object.keys(out).length ? out : undefined;
  }, [students, t, fmtNumber]);
  if (isMock) return gated(mockData.risk?.[locale]);
  return real ? { data: real, unavailable: false } : { data: undefined, unavailable: true };
}

/** Reason text for the Overview warning card, from the backend's standing_reason. */
export function useOverviewWarning(locale: 'en' | 'ar', reason?: StandingReason | null): Unavailable<{ reason: string }> {
  const { t, fmtNumber } = useI18n();
  if (isMock) return gated(mockData.warning?.[locale]);
  if (!reason) return { data: undefined, unavailable: true };
  return {
    data: { reason: t('home.warnReason', { term: reason.term, gpa: fmtNumber(reason.cumulative_gpa, 2), line: fmtNumber(reason.threshold, 2) }) },
    unavailable: false,
  };
}

// TODO(backend): this term's courses entered by the student (manual entry).
export const useThisTermCourses = (): Unavailable<ThisTermCourse[]> => gated(mockData.thisTerm);

/** The advisor's name before any reply exists, for "Who gets this" (GET /student/advisor). */
export function useAssignedAdvisor(locale: 'en' | 'ar'): Unavailable<AdvisorLabel> {
  const state = useAsync(() => (isMock ? Promise.resolve(undefined) : ext.getAssignedAdvisor()));
  if (isMock) return gated(mockData.advisor?.[locale]);
  if (state.error && !(isApiError(state.error) && state.error.status === 404)) return { data: undefined, unavailable: true };
  return fromBackend({ data: state.data ? { name: state.data.display_name } : undefined, loading: state.loading, error: state.error });
}

// TODO(backend): the plan attached to a question sent to the advisor.
export const usePlanAttachment = (): Unavailable<PlanAttachment> => gated(mockData.attachment);

// The real backend refuses a paste for another student (422 SIS_IDENTITY_MISMATCH),
// so any preview it returns already matches the signed-in account.
export const useImportIdentityCheck = (): Unavailable<ImportIdentityCheck> =>
  isMock ? gated(mockData.identity) : { data: { matches: true }, unavailable: false };
