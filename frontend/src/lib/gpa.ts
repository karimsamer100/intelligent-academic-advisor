/**
 * GPA trend helpers for the Overview spark line.
 *
 * GET /student/course-history is newest first, so the recent terms are the
 * first ones; the line is drawn oldest to newest.
 */
export function recentTermGpas(history: Array<{ term_gpa: number | null }>, count = 5): number[] {
  return history
    .map((h) => h.term_gpa)
    .filter((v): v is number => v !== null && Number.isFinite(v))
    .slice(0, count)
    .reverse();
}

/**
 * Points for a 200x30 spark line. The vertical scale follows the values (at
 * least half a grade point tall) so nothing is clipped, and x is flipped in
 * Arabic so time still reads in reading order.
 */
export function sparkPoints(values: number[], rtl: boolean): string {
  if (!values.length) return '';
  const step = values.length > 1 ? 200 / (values.length - 1) : 0;
  const lo = Math.min(...values);
  const hi = Math.max(...values);
  const span = Math.max(0.5, hi - lo);
  const mid = (hi + lo) / 2;
  const bottom = mid - span / 2;
  return values
    .map((v, i) => {
      const x = i * step;
      const y = 28 - ((v - bottom) / span) * 26;
      return `${rtl ? 200 - x : x},${y.toFixed(1)}`;
    })
    .join(' ');
}
