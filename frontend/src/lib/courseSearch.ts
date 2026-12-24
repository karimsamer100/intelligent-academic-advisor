/** "CSE 246", "cse-246" and "cse246" all find CSE246; names match by any part. */
export function matchesCourse(course: { code: string; name: string | null }, query: string): boolean {
  const q = query.trim().toLowerCase();
  if (!q) return true;
  const code = q.replace(/[\s-]+/g, '');
  return course.code.toLowerCase().includes(code) || (course.name ?? '').toLowerCase().includes(q);
}
