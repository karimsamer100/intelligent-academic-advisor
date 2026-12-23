/** Search by name or university ID; letters in the ID match in any case. */
export function matchesStudent(student: { display_name: string; university_id: string }, query: string): boolean {
  const q = query.trim().toLowerCase();
  return !q || student.display_name.toLowerCase().includes(q) || student.university_id.toLowerCase().includes(q);
}
