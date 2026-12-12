import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { api, ext, type SessionSummaryItem, type StudentProfileExtras, type StudentSummaryResponse } from '../api';
import { useAuth } from '../auth/AuthProvider';
import { useAsync } from '../hooks/useAsync';
import { useI18n } from '../i18n/I18nProvider';
import type { MessageKey } from '../i18n/en';
import { Icon, LanguageToggle, Logo, Spinner, type IconName } from './ui';

interface StudentData {
  summary: StudentSummaryResponse | undefined;
  summaryError: unknown;
  reloadSummary: () => void;
  /** TODO(backend): served by mock data until the backend has these fields. */
  extras: StudentProfileExtras | undefined;
  sessions: SessionSummaryItem[] | undefined;
  sessionsError: unknown;
  reloadSessions: () => void;
}

const StudentDataContext = createContext<StudentData | null>(null);

export function useStudentData(): StudentData {
  const ctx = useContext(StudentDataContext);
  if (!ctx) throw new Error('useStudentData must be used inside <StudentLayout>');
  return ctx;
}

const NAV: Array<{ to: string; key: MessageKey; icon: IconName; end?: boolean }> = [
  { to: '/', key: 'nav.home', icon: 'home', end: true },
  { to: '/progress', key: 'nav.progress', icon: 'chart' },
  { to: '/history', key: 'nav.history', icon: 'book' },
  { to: '/profile', key: 'nav.profile', icon: 'user' },
];

function ServiceStatus() {
  const { t } = useI18n();
  const [ok, setOk] = useState<boolean | null>(null);
  useEffect(() => {
    let alive = true;
    api
      .getHealth()
      .then(() => alive && setOk(true))
      .catch(() => alive && setOk(false));
    return () => {
      alive = false;
    };
  }, []);
  if (ok === null) return null;
  return (
    <p className="flex items-center gap-1.5 text-[12px] text-muted">
      <span className={`h-2 w-2 rounded-full ${ok ? 'bg-ok' : 'bg-danger'}`} aria-hidden />
      {t(ok ? 'nav.backend.ok' : 'nav.backend.down')}
    </p>
  );
}

function ConversationList({ onNavigate }: { onNavigate?: () => void }) {
  const { t, fmtDate } = useI18n();
  const { sessions, sessionsError, reloadSessions } = useStudentData();
  const { pathname } = useLocation();
  const sessionId = pathname.match(/^\/c\/([^/]+)/)?.[1];
  const navigate = useNavigate();
  const [deleting, setDeleting] = useState<string | null>(null);

  const remove = async (s: SessionSummaryItem) => {
    if (!window.confirm(t('nav.confirmDelete'))) return;
    setDeleting(s.session_id);
    try {
      await api.deleteSession(s.session_id);
    } catch {
      /* 404: already gone. Either way the list is reloaded. */
    } finally {
      setDeleting(null);
      reloadSessions();
      if (sessionId === s.session_id) navigate('/');
    }
  };

  if (sessionsError)
    return (
      <div className="px-3 text-[13px] text-muted">
        {t('nav.historyError')}{' '}
        <button type="button" className="underline" onClick={reloadSessions}>
          {t('common.retry')}
        </button>
      </div>
    );
  if (!sessions) return <div className="px-3"><Spinner /></div>;
  if (!sessions.length) return <p className="px-3 text-[13px] text-muted">{t('nav.noConversations')}</p>;
  return (
    <ul className="space-y-0.5">
      {sessions.map((s) => (
        <li key={s.session_id} className="group relative">
          <NavLink
            to={`/c/${s.session_id}`}
            onClick={onNavigate}
            className={({ isActive }) =>
              `block rounded-lg py-2 pe-9 ps-3 ${isActive ? 'bg-ink/[.07]' : 'hover:bg-ink/5'}`
            }
          >
            <span dir="auto" className="block truncate text-start text-sm">
              {s.title}
            </span>
            <span className="block text-[12px] text-muted">
              {fmtDate(s.updated_at)} · {s.turn_count === 1 ? t('nav.turnsOne') : t('nav.turns', { n: s.turn_count })}
            </span>
          </NavLink>
          <button
            type="button"
            onClick={() => remove(s)}
            disabled={deleting === s.session_id}
            aria-label={t('nav.deleteConversation', { title: s.title })}
            className="absolute end-1.5 top-2 rounded-md p-1.5 text-muted opacity-0 hover:bg-danger-soft hover:text-danger focus:opacity-100 group-hover:opacity-100"
          >
            <Icon name="trash" size={16} />
          </button>
        </li>
      ))}
    </ul>
  );
}

function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const { t } = useI18n();
  const { account, signOut } = useAuth();
  const navigate = useNavigate();
  return (
    <div className="flex h-full flex-col gap-5 p-3">
      <Link to="/" onClick={onNavigate} className="flex items-center gap-3 px-1 pt-1">
        <Logo />
        <span>
          <span className="block font-semibold leading-tight">{t('app.name')}</span>
          <span className="block text-[12px] text-muted">{t('app.program')}</span>
        </span>
      </Link>
      <Link
        to="/"
        state={{ fresh: Date.now() }}
        onClick={onNavigate}
        className="flex items-center justify-center gap-2 rounded-[10px] bg-primary px-3 py-2.5 text-[15px] font-medium text-white hover:bg-primary-hover"
      >
        <Icon name="plus" size={16} />
        {t('nav.newChat')}
      </Link>
      <nav aria-label={t('common.menu')}>
        <ul className="space-y-0.5">
          {NAV.map((item) => (
            <li key={item.to}>
              <NavLink
                to={item.to}
                end={item.end}
                onClick={onNavigate}
                className={({ isActive }) =>
                  `flex items-center gap-2.5 rounded-lg px-3 py-2 text-[15px] ${
                    isActive ? 'bg-ink/[.07] font-semibold' : 'text-ink/85 hover:bg-ink/5'
                  }`
                }
              >
                <Icon name={item.icon} size={18} />
                {t(item.key)}
              </NavLink>
            </li>
          ))}
        </ul>
      </nav>
      <section aria-labelledby="conv-heading" className="min-h-0 flex-1 overflow-y-auto">
        <h2 id="conv-heading" className="mb-1.5 px-3 text-[12px] font-semibold uppercase tracking-wide text-muted">
          {t('nav.conversations')}
        </h2>
        <ConversationList onNavigate={onNavigate} />
      </section>
      <div className="space-y-3 border-t border-line pt-3">
        <LanguageToggle />
        <ServiceStatus />
        <div className="flex items-center justify-between gap-2 px-1">
          <span className="truncate text-sm font-medium">{account?.display_name}</span>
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
    </div>
  );
}

export function StudentLayout() {
  const { t } = useI18n();
  const location = useLocation();
  const [drawer, setDrawer] = useState(false);
  const summary = useAsync(() => api.getStudentSummary());
  const extras = useAsync(() => ext.getProfileExtras());
  const sessions = useAsync(() => api.listSessions(20).then((r) => r.sessions));
  const reloadSessions = useCallback(() => sessions.reload(), [sessions]);

  useEffect(() => setDrawer(false), [location.pathname]);
  useEffect(() => {
    if (!drawer) return;
    const onKey = (e: globalThis.KeyboardEvent) => e.key === 'Escape' && setDrawer(false);
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [drawer]);

  const value: StudentData = {
    summary: summary.data,
    summaryError: summary.error,
    reloadSummary: summary.reload,
    extras: extras.data,
    sessions: sessions.data,
    sessionsError: sessions.error,
    reloadSessions,
  };

  return (
    <StudentDataContext.Provider value={value}>
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:start-2 focus:top-2 focus:z-50 focus:rounded focus:bg-surface focus:p-2">
        {t('common.skip')}
      </a>
      <div className="flex min-h-screen">
        <aside className="sticky top-0 hidden h-screen w-[272px] shrink-0 border-e border-line bg-surface lg:block">
          <SidebarContent />
        </aside>
        {drawer && (
          <div className="fixed inset-0 z-40 lg:hidden" role="dialog" aria-modal="true" aria-label={t('common.menu')}>
            <button type="button" aria-label={t('common.close')} className="absolute inset-0 bg-ink/40" onClick={() => setDrawer(false)} />
            <aside className="absolute inset-y-0 start-0 w-[84%] max-w-[300px] bg-surface shadow-xl">
              <SidebarContent onNavigate={() => setDrawer(false)} />
            </aside>
          </div>
        )}
        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-30 flex items-center gap-3 border-b border-line bg-surface/95 px-3 py-2.5 backdrop-blur lg:hidden">
            <button type="button" onClick={() => setDrawer(true)} aria-label={t('common.menu')} aria-expanded={drawer} className="rounded-md p-2 hover:bg-ink/5">
              <Icon name="menu" />
            </button>
            <Link to="/" className="flex items-center gap-2 font-semibold">
              <Logo />
              {t('app.name')}
            </Link>
          </header>
          <main id="main" className="flex min-w-0 flex-1 flex-col">
            <Outlet />
          </main>
        </div>
      </div>
    </StudentDataContext.Provider>
  );
}

export function PageShell({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
  return <div className={`mx-auto w-full ${wide ? 'max-w-6xl' : 'max-w-4xl'} px-4 py-6 sm:px-8 sm:py-10`}>{children}</div>;
}
