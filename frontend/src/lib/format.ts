import { isApiError } from '../api';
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
  'NETWORK_ERROR',
  'CHAT_SESSION_NOT_FOUND',
  'CHAT_SESSION_BUSY',
  'CHAT_SESSION_TURN_LIMIT',
  'CHAT_STORAGE_UNAVAILABLE',
  'CHAT_IDENTITY_UNAVAILABLE',
  'VALIDATION_ERROR',
  'STUDENT_NOT_FOUND',
]);

/** Which translated message explains an error. */
export function errorKey(error: unknown): MessageKey {
  if (isApiError(error) && KNOWN_ERRORS.has(String(error.code))) return `err.${error.code}` as MessageKey;
  if (isApiError(error) && (error.code === 'DATABASE_UNAVAILABLE' || error.status === 503)) return 'err.CHAT_STORAGE_UNAVAILABLE';
  return 'err.generic';
}
