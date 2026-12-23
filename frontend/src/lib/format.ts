import { isApiError, type AdvisorReply } from '../api';
import type { MessageKey } from '../i18n/en';

export const DASH = '—';

/** Null-safe number: null/undefined show "—", never 0. */
export function num(value: number | null | undefined, format: (v: number) => string = String): string {
  return value === null || value === undefined || Number.isNaN(value) ? DASH : format(value);
}

/** "R23" / "2023" → "2023"; "R18" → "2018". Unknown values are shown as they are. */
export function regulationYear(regulation: string | null | undefined): string {
  if (!regulation) return DASH;
  const m = String(regulation).match(/^R?(\d{2})$/i);
  if (m) return `20${m[1]}`;
  return String(regulation);
}

export function programName(program: string | null | undefined, locale: 'en' | 'ar'): string {
  if (!program) return DASH;
  if (program === 'CAIE') return locale === 'ar' ? 'هندسة الحاسبات والذكاء الاصطناعي' : 'Computer & AI Engineering';
  return program;
}

const KNOWN_ERRORS = new Set([
  'TIMEOUT',
  'PLAN_CHANGED',
  'CURRENT_COURSES_CHANGED',
  'RECORD_WOULD_LOSE_COURSES',
  'NETWORK_ERROR',
  'CHAT_SESSION_NOT_FOUND',
  'CHAT_SESSION_BUSY',
  'CHAT_SESSION_TURN_LIMIT',
  'CHAT_STORAGE_UNAVAILABLE',
  'CHAT_IDENTITY_UNAVAILABLE',
  'CHAT_NOT_AVAILABLE',
  'VALIDATION_ERROR',
  'STUDENT_DATA_UNAVAILABLE',
  'ACADEMIC_DATA_UNAVAILABLE',
  'PLAN_DATA_UNAVAILABLE',
  'STUDENT_NOT_FOUND',
  'REVIEW_CASE_REPLY_LIMIT',
]);

/** Which translated message explains an error. */
export function errorKey(error: unknown): MessageKey {
  if (isApiError(error) && KNOWN_ERRORS.has(String(error.code))) return `err.${error.code}` as MessageKey;
  if (isApiError(error) && (error.code === 'DATABASE_UNAVAILABLE' || error.status === 503)) return 'err.unavailable';
  return 'err.generic';
}

const AR_LEVELS: Record<string, string> = {
  '1': 'الأول', '2': 'التاني', '3': 'التالت', '4': 'الرابع', '5': 'الخامس',
  // The names SIS uses for the levels.
  freshmen: 'الأول (Freshmen)', freshman: 'الأول (Freshman)', sophomore: 'التاني (Sophomore)', junior: 'التالت (Junior)', senior: 'الرابع (Senior)',
};

/** "2" → "2" in English, "التاني" in Arabic (plain digits for levels the design doesn't spell out). */
export function levelLabel(level: string, locale: 'en' | 'ar'): string {
  return locale === 'ar' ? (AR_LEVELS[level.toLowerCase()] ?? level) : level;
}

/** Arabic-Indic and Persian digits to Latin, so terms and course names read like course codes. */
export function latinDigits(text: string): string {
  return text.replace(/[\u0660-\u0669]/g, (d) => String(d.charCodeAt(0) - 0x660)).replace(/[\u06F0-\u06F9]/g, (d) => String(d.charCodeAt(0) - 0x6f0));
}

/** Short display form of a case id: the backend's are UUIDs, so show their first 8 characters. */
export function caseLabel(caseId: string): string {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-/i.test(caseId) ? caseId.slice(0, 8).toUpperCase() : caseId;
}

/** "3 days" / "5 hours" since an ISO time. Display only. */
export function waitingAge(iso: string, locale: 'en' | 'ar', now = Date.now()): string {
  const minutes = Math.max(1, Math.floor((now - new Date(iso).getTime()) / 60_000));
  const hours = Math.floor(minutes / 60);
  const [n, unit] = hours >= 24 ? [Math.floor(hours / 24), 'day'] : hours >= 1 ? [hours, 'hour'] : [minutes, 'minute'];
  return new Intl.NumberFormat(locale === 'ar' ? 'ar-u-nu-latn' : 'en', { style: 'unit', unit, unitDisplay: 'long' }).format(n);
}

/** The reply thread of a case, oldest first, falling back to the single reply. */
export function repliesOf(c: { advisor_reply: AdvisorReply | null; advisor_replies?: AdvisorReply[] }): AdvisorReply[] {
  if (c.advisor_replies && c.advisor_replies.length) return c.advisor_replies;
  return c.advisor_reply ? [c.advisor_reply] : [];
}

/** A code, ID or grade inside a sentence: without this, Arabic text shows "B+" as "+B". */
export const ltr = (text: string): string => `\u2066${text}\u2069`;
