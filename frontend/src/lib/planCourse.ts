import type { PlanCourse } from '../api';
import type { useI18n } from '../i18n/I18nProvider';

type I18n = Pick<ReturnType<typeof useI18n>, 't' | 'fmtNumber'>;

/** What the student still has to pass before this course; empty when nothing is known to be missing. */
export function needsText({ t, fmtNumber }: I18n, c: PlanCourse): string {
  const conditional = c.status === 'CONDITIONAL';
  const together = !!c.missing.length && c.missing.every((code) => c.with_same_term?.includes(code));
  return [
    c.if_passed?.length
      ? t('pb.ifPassed', { codes: c.if_passed.join(', ') })
      : c.missing.length
        ? t(together ? 'pb.needsOrWith' : 'pb.needs', { codes: c.missing.join(', ') })
        : '',
    c.needs_hours == null
      ? ''
      : conditional
        ? t('pb.ifHours', { n: fmtNumber(c.needs_hours) })
        : c.has_hours == null
          ? t('pb.needsHoursOnly', { n: fmtNumber(c.needs_hours) })
          : t('pb.needsHours', { n: fmtNumber(c.needs_hours), have: fmtNumber(c.has_hours) }),
  ].filter(Boolean).join(' · ');
}

/**
 * Whether the picker refuses a course. A course whose only missing prerequisites
 * may be taken in the same term opens once they are in the plan; the backend
 * still checks the whole plan. Too few passed hours cannot be fixed that way.
 */
export function blockedInPicker(
  course: { status: string; missing: string[]; with_same_term?: string[]; needs_hours?: number | null },
  inPlan: ReadonlySet<string>,
): boolean {
  if (course.status !== 'NOT_ELIGIBLE') return false;
  if (course.needs_hours != null) return true;
  const together = course.with_same_term ?? [];
  return !course.missing.length || !course.missing.every((code) => together.includes(code) && inPlan.has(code));
}
