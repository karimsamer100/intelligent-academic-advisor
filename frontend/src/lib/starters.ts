/**
 * Starting questions on the home page, about courses this student has not passed
 * or started. Codes only decide which names to offer; the assistant checks the rest.
 */
interface Starter {
  /** Course code per regulation. */
  codes: { R23: string; R18: string };
  en: string;
  ar: string;
}

const STARTERS: Starter[] = [
  { codes: { R23: 'CSE246', R18: 'CSE335' }, en: 'Operating Systems', ar: 'نظم التشغيل' },
  { codes: { R23: 'CSE243', R18: 'CSE331' }, en: 'Data Structures', ar: 'هياكل البيانات' },
  { codes: { R23: 'CSE245', R18: 'CSE332' }, en: 'Algorithms', ar: 'الخوارزميات' },
  { codes: { R23: 'PHM113', R18: 'PHM111' }, en: 'Probability', ar: 'الاحتمالات' },
  { codes: { R23: 'CSE244', R18: 'CSE333' }, en: 'Databases', ar: 'قواعد البيانات' },
  { codes: { R23: 'CSE281', R18: 'CSE472' }, en: 'Artificial Intelligence', ar: 'الذكاء الاصطناعي' },
];

export function starterCourses(regulation: string | null | undefined, taken: string[], locale: 'en' | 'ar'): string[] {
  const reg = regulation === 'R18' || regulation === '2018' ? 'R18' : 'R23';
  const done = new Set(taken);
  return STARTERS.filter((s) => !done.has(s.codes[reg])).map((s) => s[locale]);
}
