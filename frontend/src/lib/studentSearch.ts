/** Letters Arabic writers use for one another (أ إ آ ا, ى ي, ة ه), without vowel marks. */
function plain(text: string): string {
  return text
    .toLowerCase()
    .replace(/[\u064B-\u0652\u0640]/g, '')
    .replace(/[أإآ]/g, 'ا')
    .replace(/ى/g, 'ي')
    .replace(/ة/g, 'ه')
    .trim();
}

/** Search by English or Arabic name, or university ID; letters in the ID match in any case. */
export function matchesStudent(
  student: { display_name: string; display_name_ar?: string | null; university_id: string },
  query: string,
): boolean {
  const q = plain(query);
  return !q || [student.display_name, student.display_name_ar ?? '', student.university_id].some((x) => plain(x).includes(q));
}
