import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { ar } from './ar';
import { en, type MessageKey } from './en';

export type Locale = 'en' | 'ar';
type Vars = Record<string, string | number>;

/** Which of the forms of `{n|…}` a number takes: English one/other, Arabic one/two/few/other. */
function pluralForm(locale: Locale, n: number, forms: string[]): string {
  if (locale === 'en') return n === 1 ? forms[0] : forms[1];
  const tail = n % 100;
  if (n === 1) return forms[0];
  if (n === 2) return forms[1];
  return Number.isInteger(n) && tail >= 3 && tail <= 10 ? forms[2] : forms[3];
}

/**
 * Fills a message. `{name}` is replaced by the value; `{n|1 course|# courses}` picks
 * the form that fits the number, with `#` standing for it.
 */
export function fillMessage(locale: Locale, template: string, vars?: Vars): string {
  if (!vars) return template;
  return template.replace(/\{(\w+)(?:\|([^}]*))?\}/g, (whole, name: string, forms?: string) => {
    const value = vars[name];
    if (value === undefined) return whole;
    if (forms === undefined) return String(value);
    const n = Number(String(value).replace(/[,٬]/g, ''));
    return pluralForm(locale, n, forms.split('|')).replace('#', String(value));
  });
}

const DICTS = { en, ar } as const;
const STORAGE_KEY = 'aa.locale';

interface I18nValue {
  locale: Locale;
  dir: 'ltr' | 'rtl';
  setLocale: (locale: Locale) => void;
  toggleLocale: () => void;
  t: (key: MessageKey, vars?: Vars) => string;
  /** Same as t, in a given locale (an answer's labels follow the answer's language). */
  tIn: (locale: Locale, key: MessageKey, vars?: Vars) => string;
  /** Locale-aware number (Latin digits in both languages, to match course codes). */
  fmtNumber: (value: number, digits?: number) => string;
  fmtDate: (iso: string, withTime?: boolean) => string;
}

const I18nContext = createContext<I18nValue | null>(null);

function initialLocale(): Locale {
  try {
    const saved = window.localStorage.getItem(STORAGE_KEY);
    if (saved === 'en' || saved === 'ar') return saved;
  } catch {
    /* ignore */
  }
  return navigator.language?.toLowerCase().startsWith('ar') ? 'ar' : 'en';
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [locale, setLocaleState] = useState<Locale>(initialLocale);
  const dir = locale === 'ar' ? 'rtl' : 'ltr';

  useEffect(() => {
    // The whole UI flips with the locale. Answers set their own dir from `language`.
    document.documentElement.lang = locale;
    document.documentElement.dir = dir;
    try {
      window.localStorage.setItem(STORAGE_KEY, locale);
    } catch {
      /* ignore */
    }
  }, [locale, dir]);

  const tIn = useCallback((loc: Locale, key: MessageKey, vars?: Vars) => {
    const template = DICTS[loc][key] ?? en[key] ?? key;
    return fillMessage(loc, template, vars);
  }, []);
  const t = useCallback((key: MessageKey, vars?: Vars) => tIn(locale, key, vars), [locale, tIn]);

  const value = useMemo<I18nValue>(() => {
    const tag = locale === 'ar' ? 'ar-EG-u-nu-latn' : 'en-GB';
    return {
      locale,
      dir,
      setLocale: setLocaleState,
      toggleLocale: () => setLocaleState((l) => (l === 'ar' ? 'en' : 'ar')),
      t,
      tIn,
      fmtNumber: (value, digits = 0) =>
        new Intl.NumberFormat(tag, { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(value),
      fmtDate: (iso, withTime = false) => {
        const d = new Date(iso);
        if (Number.isNaN(d.getTime())) return iso;
        return new Intl.DateTimeFormat(tag, {
          day: 'numeric',
          month: 'short',
          ...(withTime ? { hour: '2-digit', minute: '2-digit' } : {}),
        }).format(d);
      },
    };
  }, [locale, dir, t, tIn]);

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nValue {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error('useI18n must be used inside <I18nProvider>');
  return ctx;
}
