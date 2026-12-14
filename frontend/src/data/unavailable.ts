/**
 * Data the design shows but the backend does not provide yet. In real mode each
 * hook returns `{ data: undefined, unavailable: true }` and the screen renders its
 * designed empty/unavailable state. Design-matching sample data exists only when
 * mock mode, and lives in ./mock (never in src/api/mock).
 */
import { isMock, mockData } from './mock';

export interface Unavailable<T> {
  data: T | undefined;
  unavailable: boolean;
}

function gated<T>(sample: T | undefined): Unavailable<T> {
  return isMock && sample !== undefined ? { data: sample, unavailable: false } : { data: undefined, unavailable: true };
}

export interface PlanOpenCourse {
  code: string;
  name: string;
  credits: number;
  /** Plain reason it is open, e.g. "Logic Design (CSE131) passed, B." */
  why: string;
  /** True when it opens only if a current-term course is passed. */
  conditional: boolean;
}
export interface PlanBlockedCourse {
  code: string;
  name: string;
  credits: number;
  /** What is missing, e.g. "Data Structures (CSE241). Earliest: Fall 2027." */
  missing: string;
}
export interface PlanPassedCourse {
  code: string;
  name: string;
  credits: number;
  grade: string;
}
/** Eligibility is decided by the backend (Planning Engine). The frontend only lists it and adds up the hours. */
export interface PlanNextTerm {
  term: string;
  registrationOpens: string | null;
  open: PlanOpenCourse[];
  blocked: PlanBlockedCourse[];
  passed: PlanPassedCourse[];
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
  required: number;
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

// TODO(backend): per-course eligibility (eligible / blocked / passed) for the next term, from the Planning Engine.
export const usePlanNextTerm = (locale: 'en' | 'ar'): Unavailable<PlanNextTerm> => gated(mockData.plan?.[locale]);

// TODO(backend): requirement groups with missing courses, plus next-step lines.
export const useDegreeRequirements = (locale: 'en' | 'ar'): Unavailable<DegreeRequirements> => gated(mockData.degree?.[locale]);

// TODO(backend): advisor-side risk label and its reason, keyed by student_id.
export const useAdvisorRisk = (locale: 'en' | 'ar'): Unavailable<Record<string, AdvisorRisk>> => gated(mockData.risk?.[locale]);

// TODO(backend): reason text for the Overview warning card.
export const useOverviewWarning = (locale: 'en' | 'ar'): Unavailable<{ reason: string }> => gated(mockData.warning?.[locale]);

// TODO(backend): this term's courses entered by the student (manual entry).
export const useThisTermCourses = (): Unavailable<ThisTermCourse[]> => gated(mockData.thisTerm);

// TODO(backend): the advisor's name before any reply exists, for "Who gets this".
export const useAssignedAdvisor = (locale: 'en' | 'ar'): Unavailable<AdvisorLabel> => gated(mockData.advisor?.[locale]);

// TODO(backend): the plan attached to a question sent to the advisor.
export const usePlanAttachment = (): Unavailable<PlanAttachment> => gated(mockData.attachment);

// The real backend refuses a paste for another student (422 SIS_IDENTITY_MISMATCH),
// so any preview it returns already matches the signed-in account.
export const useImportIdentityCheck = (): Unavailable<ImportIdentityCheck> =>
  isMock ? gated(mockData.identity) : { data: { matches: true }, unavailable: false };
