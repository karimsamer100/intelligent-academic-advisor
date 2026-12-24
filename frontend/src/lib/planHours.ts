import type { MessageKey } from '../i18n/en';

type T = (key: MessageKey, vars?: Record<string, string | number>) => string;

/** Hours of the courses whose hours are known, and how many are not. */
export function knownHours(courses: Array<{ credit_hours: number | null }>): { hours: number; unknown: number } {
  return {
    hours: courses.reduce((sum, c) => sum + (c.credit_hours ?? 0), 0),
    unknown: courses.filter((c) => c.credit_hours === null).length,
  };
}

/** "18 hours", or "At least 15 hours" when a course has no known hours. */
export function hoursLine(t: T, fmt: (n: number) => string, { hours, unknown }: { hours: number; unknown: number }): string {
  return t(unknown ? 'pb.hoursAtLeast' : 'pl.hours', { n: fmt(hours) });
}

/** The load of a checked plan against its limit. An unknown total is said, never shown as 0. */
export function loadLines(
  t: T,
  fmt: (n: number) => string,
  load: { total: number | null; maxHours: number | null; maxCourses?: number | null; overLimit: boolean },
): string[] {
  const { total, maxHours, maxCourses, overLimit } = load;
  if (total === null) return [t('pb.loadNoTotal')];
  if (maxHours === null) return [t('pb.loadUnknown', { n: fmt(total) })];
  const lines = [t('pb.loadMax', { n: fmt(total), m: fmt(maxHours) })];
  // The bylaw allows the larger of an hour limit and a course limit.
  if (total > maxHours && !overLimit)
    lines.push(maxCourses ? t('pb.byCount', { m: fmt(maxHours), c: fmt(maxCourses) }) : t('pb.byCountPlain', { m: fmt(maxHours) }));
  return lines;
}
