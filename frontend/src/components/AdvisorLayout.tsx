import { createContext, useContext, type ReactNode } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { PageBoundary } from './PageBoundary';
import { type ReviewCase } from '../api';
import { useAdvisorCases } from '../data';
import { useAuth } from '../auth/AuthProvider';
import { Logo } from './Logo';
import { useAutoRefresh } from '../hooks/useAutoRefresh';
import { useI18n } from '../i18n/I18nProvider';
import type { MessageKey } from '../i18n/en';
import { GLYPH, Glyph, initialsOf, LangButton } from './shell';
import { Icon } from './ui';

interface AdvisorData {
  cases: ReviewCase[] | undefined;
  casesError: unknown;
  reloadCases: () => void;
  /** Reads the list again without a loading or error state. */
  refreshCases: () => void;
}

const AdvisorDataContext = createContext<AdvisorData | null>(null);

export function useAdvisorData(): AdvisorData {
  const ctx = useContext(AdvisorDataContext);
  if (!ctx) throw new Error('useAdvisorData must be used inside <AdvisorLayout>');
  return ctx;
}

const ITEMS: Array<{ to: string; key: MessageKey; glyph: keyof typeof GLYPH; end?: boolean; match?: (p: string) => boolean }> = [
  { to: '/advisor', key: 'adv.queue', glyph: 'cases', end: false, match: (p) => p === '/advisor' || p.startsWith('/advisor/cases') },
  { to: '/advisor/students', key: 'adv.students', glyph: 'record', match: (p) => p.startsWith('/advisor/students') },
];

function AdvisorNav({ open, vertical }: { open: number; vertical: boolean }) {
  const { t, fmtNumber } = useI18n();
  const { pathname } = useLocation();
  return (
    <ul className={vertical ? undefined : '!flex-row gap-1'}>
      {ITEMS.map((item) => {
        const on = item.match ? item.match(pathname) : false;
        return (
          <li key={item.to}>
            <NavLink to={item.to} className={`n2-i${on ? ' on' : ''}`} aria-current={on ? 'page' : undefined}>
              <Glyph d={GLYPH[item.glyph]} />
              <span>{t(item.key)}</span>
              {item.key === 'adv.queue' && open > 0 && (
                <span className="n2-cnt" aria-label={t('adv.queueWaiting', { n: open })}>
                  {fmtNumber(open)}
                </span>
              )}
            </NavLink>
          </li>
        );
      })}
    </ul>
  );
}

export function AdvisorLayout() {
  const { t, locale } = useI18n();
  const { pathname } = useLocation();
  const { account, signOut } = useAuth();
  const navigate = useNavigate();
  const cases = useAdvisorCases();
  const open = cases.data?.filter((c) => c.status !== 'REVIEWED' && c.advisor_reply === null).length ?? 0;
  useAutoRefresh(cases.refresh);
  const leave = async () => {
    await signOut();
    navigate('/sign-in');
  };

  return (
    <AdvisorDataContext.Provider value={{ cases: cases.data, casesError: cases.error, reloadCases: cases.reload, refreshCases: cases.refresh }}>
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:start-2 focus:top-2 focus:z-50 focus:rounded focus:bg-surface focus:p-2">
        {t('common.skip')}
      </a>
      <div className="flex min-h-screen flex-col lg:flex-row">
        <aside className="hidden shrink-0 lg:sticky lg:top-0 lg:block lg:h-screen">
          <nav className="n2" aria-label={t('adv.workspace')} lang={locale} style={{ lineHeight: locale === 'ar' ? 1.6 : 1.4 }}>
            <Link to="/advisor" className="n2-brand">
              <Logo variant="dark" size={30} />
              <span>{t('app.name')}</span>
            </Link>
            <AdvisorNav open={open} vertical />
            <div className="n2-me">
              <p className="flex gap-2 text-[12.5px] text-[#97A3BF]">
                <Icon name="lock" size={15} className="mt-0.5" />
                {t('adv.privacy')}
              </p>
              <div className="n2-who">
                <span className="n2-av" aria-hidden="true">{initialsOf(account?.display_name)}</span>
                <span className="min-w-0 flex-1">
                  <strong className="truncate">{account?.display_name}</strong>
                  <small>{t('adv.role')}</small>
                </span>
                <button
                  type="button"
                  onClick={leave}
                  aria-label={t('common.signOut')}
                  title={t('common.signOut')}
                  className="rounded-md p-1.5 text-[#97A3BF] hover:bg-[#1E2A48] hover:text-white"
                >
                  <Icon name="signout" className="rtl:-scale-x-100" />
                </button>
              </div>
              <LangButton />
            </div>
          </nav>
        </aside>
        <header className="bg-[#162139] text-[#DFE3EB] lg:hidden">
          <div className="flex items-center justify-between gap-3 p-3">
            <Link to="/advisor" className="n2-brand !p-0 !pb-0">
              <Logo variant="dark" size={30} />
              <span>{t('app.name')}</span>
            </Link>
            <span className="flex items-center gap-1">
              <LangButton className="n2-lang" />
              <button type="button" onClick={leave} aria-label={t('common.signOut')} title={t('common.signOut')} className="grid h-11 w-11 place-items-center rounded-md text-[#B5BED2] hover:bg-[#1E2A48] hover:text-white">
                <Icon name="signout" className="rtl:-scale-x-100" />
              </button>
            </span>
          </div>
          <nav className="n2 !h-auto !w-auto !px-3 !pb-3 !pt-0 [&_.n2-i.on::before]:hidden" aria-label={t('adv.workspace')}>
            <AdvisorNav open={open} vertical={false} />
          </nav>
        </header>
        <main id="main" className="min-w-0 flex-1">
          <PageBoundary page={pathname}>
              <Outlet />
            </PageBoundary>
        </main>
      </div>
    </AdvisorDataContext.Provider>
  );
}

/** Page frame for every advisor screen (v2 look). */
export function AdvisorShell({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
  return (
    <div className="k-body">
      <div className="k-scroll">
        <div className="k-in gap-3.5 px-4 pb-7 pt-[18px] lg:gap-[18px] lg:px-10 lg:pb-10 lg:pt-8" style={{ maxWidth: wide ? 1120 : 960 }}>
          {children}
        </div>
      </div>
    </div>
  );
}
