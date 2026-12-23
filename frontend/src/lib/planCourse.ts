/**
 * Whether the picker refuses a course. A course whose only missing prerequisites
 * may be taken in the same term opens once they are in the plan; the backend
 * still checks the whole plan.
 */
export function blockedInPicker(
  course: { status: string; missing: string[]; with_same_term?: string[] },
  inPlan: ReadonlySet<string>,
): boolean {
  if (course.status !== 'NOT_ELIGIBLE') return false;
  const together = course.with_same_term ?? [];
  return !course.missing.length || !course.missing.every((code) => together.includes(code) && inPlan.has(code));
}
