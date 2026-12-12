import { useEffect, useState } from 'react';
import { useI18n } from '../i18n/I18nProvider';

/** Nav glyph paths from the v2 Navigation design. */
export const GLYPH = {
  overview: 'M4 11 12 4l8 7v9H4zM10 20v-5h4v5',
  plan: 'M4 6h16v14H4zM4 10h16M9 3v4M15 3v4M8 14h3M13 14h3M8 17h3',
  progress: 'M5 20V11M12 20V4M19 20v-6',
  record: 'M5 4h14v16H5zM8.5 9h7M8.5 13h7M8.5 17h4',
  cases: 'M12 4.5a3.5 3.5 0 1 1 0 7a3.5 3.5 0 1 1 0-7M5 20c.8-3.6 3.6-5.5 7-5.5s6.2 1.9 7 5.5',
  import: 'M12 4v11M7 10l5 5 5-5M5 20h14',
  ask: 'M5 5h14v10h-9l-4 4v-4H5z',
  more: 'M5 12h.01M12 12h.01M19 12h.01',
  globe:
    'M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18M3 12h18M12 3c2.5 2.7 3.7 5.7 3.7 9s-1.2 6.3-3.7 9c-2.5-2.7-3.7-5.7-3.7-9S9.5 5.7 12 3',
  out: 'M15 6l-6 6 6 6',
  chev: 'M9 6l6 6-6 6',
} as const;

export function Glyph({ d, size = 20, stroke = 1.9 }: { d: string; size?: number; stroke?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={stroke} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d={d} />
    </svg>
  );
}

const CAP = 'M3 9.5 12 5l9 4.5-9 4.5zM7 11.5V16c1.5 1.4 3.2 2 5 2s3.5-.6 5-2v-4.5';

/** Brand tile: light pink on dark surfaces, plum on light ones. */
export function BrandMark({ on = 'dark' }: { on?: 'dark' | 'light' }) {
  return (
    <span
      aria-hidden="true"
      className={`grid shrink-0 place-items-center rounded-lg ${on === 'dark' ? 'bg-pink text-plum' : 'bg-plum text-white'}`}
      style={{ width: 30, height: 30 }}
    >
      <Glyph d={CAP} size={18} stroke={2.1} />
    </span>
  );
}

/** Two-letter initials from a display name (leading "Dr." dropped). */
export function initialsOf(name: string | undefined | null): string {
  if (!name) return '';
  return name
    .replace(/^(Dr\.?|د\.?)\s*/i, '')
    .split(/\s+/)
    .filter(Boolean)
    .map((p) => Array.from(p)[0])
    .join(/[\u0600-\u06FF]/.test(name) ? ' ' : '')
    .slice(0, 5);
}

/** True at the lg breakpoint and up (the desktop shell). */
export function useIsDesktop(): boolean {
  const query = '(min-width: 1024px)';
  const [match, setMatch] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const mq = window.matchMedia(query);
    const on = () => setMatch(mq.matches);
    mq.addEventListener('change', on);
    return () => mq.removeEventListener('change', on);
  }, []);
  return match;
}

/** Language switch styled as a quiet sidebar button. */
export function LangButton({ className = 'n2-lang' }: { className?: string }) {
  const { t, toggleLocale, locale } = useI18n();
  return (
    <button type="button" className={className} onClick={toggleLocale} lang={locale === 'ar' ? 'en' : 'ar'}>
      <Glyph d={GLYPH.globe} size={18} stroke={1.7} />
      <span>{t('nav.langSwitch')}</span>
    </button>
  );
}
