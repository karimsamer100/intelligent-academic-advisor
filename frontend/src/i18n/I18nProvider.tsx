import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { ar } from './ar';
import { en, type MessageKey } from './en';

export type Locale = 'en' | 'ar';
type Vars = Record<string, string | number>;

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
    document.title = DICTS[locale]['app.name'];
    try {
      window.localStorage.setItem(STORAGE_KEY, locale);
    } catch {
      /* ignore */
    }
  }, [locale, dir]);

  const tIn = useCallback((loc: Locale, key: MessageKey, vars?: Vars) => {
    const template = DICTS[loc][key] ?? en[key] ?? key;
    return vars ? template.replace(/\{(\w+)\}/g, (_, name: string) => String(vars[name] ?? `{${name}}`)) : template;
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
