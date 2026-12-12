import { createContext, useContext, type ReactNode } from 'react';
import { Link, NavLink, Outlet, useNavigate } from 'react-router-dom';
import { ext, type ReviewCase } from '../api';
import { useAuth } from '../auth/AuthProvider';
import { useAsync } from '../hooks/useAsync';
import { useI18n } from '../i18n/I18nProvider';
import type { MessageKey } from '../i18n/en';
import { Icon, LanguageToggle, Logo, type IconName } from './ui';

interface AdvisorData {
  cases: ReviewCase[] | undefined;
  casesError: unknown;
  reloadCases: () => void;
}

const AdvisorDataContext = createContext<AdvisorData | null>(null);

export function useAdvisorData(): AdvisorData {
  const ctx = useContext(AdvisorDataContext);
  if (!ctx) throw new Error('useAdvisorData must be used inside <AdvisorLayout>');
  return ctx;
}

const NAV: Array<{ to: string; key: MessageKey; icon: IconName; end?: boolean }> = [
  { to: '/advisor', key: 'adv.home', icon: 'home', end: true },
  { to: '/advisor/students', key: 'adv.students', icon: 'users' },
  { to: '/advisor/cases', key: 'adv.cases', icon: 'inbox' },
];

export function AdvisorLayout() {
  const { t } = useI18n();
  const { account, signOut } = useAuth();
  const navigate = useNavigate();
  // TODO(backend): advisor review cases.
  const cases = useAsync(() => ext.listAdvisorCases());
  const open = cases.data?.filter((c) => c.status !== 'REVIEWED').length ?? 0;

  const nav = (
    <nav aria-label={t('adv.workspace')}>
      <ul className="flex gap-1 lg:flex-col lg:gap-0.5">
        {NAV.map((item) => (
          <li key={item.to}>
            <NavLink
              to={item.to}
              end={item.end}
              className={({ isActive }) =>
                `flex items-center gap-2.5 whitespace-nowrap rounded-lg px-3 py-2 text-[15px] ${
                  isActive ? 'bg-ink/[.07] font-semibold lg:shadow-[inset_3px_0_0_var(--color-signal)] rtl:lg:shadow-[inset_-3px_0_0_var(--color-signal)]' : 'text-ink/85 hover:bg-ink/5'
                }`
              }
            >
              <Icon name={item.icon} size={18} />
              <span className="flex-1">{t(item.key)}</span>
              {item.key === 'adv.cases' && open > 0 && (
                <span className="rounded-full bg-primary px-2 text-[12px] font-semibold text-white">
                  {open}
                  <span className="sr-only"> {t('adv.filter.open')}</span>
                </span>
              )}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  );

  return (
    <AdvisorDataContext.Provider value={{ cases: cases.data, casesError: cases.error, reloadCases: cases.reload }}>
      <div className="flex min-h-screen flex-col lg:flex-row">
        <aside className="border-b border-line bg-surface lg:sticky lg:top-0 lg:flex lg:h-screen lg:w-[256px] lg:shrink-0 lg:flex-col lg:border-b-0 lg:border-e">
          <div className="flex items-center justify-between gap-3 p-3 lg:block lg:p-4">
            <Link to="/advisor" className="flex items-center gap-3">
              <Logo />
              <span>
                <span className="block font-semibold leading-tight">{t('app.name')}</span>
                <span className="block text-[12px] text-muted">{t('adv.workspace')}</span>
              </span>
            </Link>
            <div className="lg:hidden">
              <LanguageToggle />
            </div>
          </div>
          <div className="overflow-x-auto px-3 pb-2 lg:mt-4 lg:flex-1 lg:pb-0">{nav}</div>
          <div className="hidden space-y-4 border-t border-line p-4 lg:block">
            <p className="flex gap-2 text-[13px] text-muted">
              <Icon name="lock" size={15} className="mt-0.5" />
              {t('adv.privacy')}
            </p>
            <LanguageToggle />
            <div className="flex items-center justify-between gap-2">
              <span className="flex min-w-0 items-center gap-2">
                <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-primary text-[13px] font-semibold text-white" aria-hidden>
                  {account?.display_name.replace(/^Dr\.\s*/, '').split(' ').map((p) => p[0]).join('').slice(0, 2)}
                </span>
                <span className="truncate text-sm font-medium">{account?.display_name}</span>
              </span>
              <button
                type="button"
                onClick={async () => {
                  await signOut();
                  navigate('/sign-in');
                }}
                aria-label={t('common.signOut')}
                title={t('common.signOut')}
                className="rounded-md p-1.5 text-muted hover:bg-ink/5 hover:text-ink"
              >
                <Icon name="signout" className="rtl:-scale-x-100" />
              </button>
            </div>
          </div>
        </aside>
        <main id="main" className="min-w-0 flex-1">
          <Outlet />
        </main>
      </div>
    </AdvisorDataContext.Provider>
  );
}

export function AdvisorShell({ children }: { children: ReactNode }) {
  return <div className="mx-auto w-full max-w-6xl px-4 py-6 sm:px-8 sm:py-10">{children}</div>;
}
