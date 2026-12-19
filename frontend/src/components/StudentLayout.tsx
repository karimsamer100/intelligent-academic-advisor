import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from 'react';
import { Link, NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom';
import { type SessionSummaryItem, type StudentProfileExtras, type StudentSummaryResponse } from '../api';
import { useAuth } from '../auth/AuthProvider';
import { deleteSession, getHealth, useProfileExtras, useSessions, useStudentSummary } from '../data';
import { Logo } from './Logo';
import { useI18n } from '../i18n/I18nProvider';
import type { MessageKey } from '../i18n/en';
import { levelLabel, regulationYear } from '../lib/format';
import { GLYPH, Glyph, initialsOf, LangButton } from './shell';
import { Icon, Spinner } from './ui';

interface StudentData {
  summary: StudentSummaryResponse | undefined;
  summaryError: unknown;
  reloadSummary: () => void;
  /** Re-reads summary and profile, e.g. right after a record import. */
  reloadRecord: () => void;
  /** GET /student/profile (undefined until the first import). */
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

/**
 * Shown only when the API can't be reached. /health is a liveness check, not
 * proof that the model, document search and database all work, so a green
 * "online" would promise too much.
 */
function ServiceStatus() {
  const { t } = useI18n();
  const [ok, setOk] = useState<boolean | null>(null);
  useEffect(() => {
    let alive = true;
    getHealth()
      .then(() => alive && setOk(true))
      .catch(() => alive && setOk(false));
    return () => {
      alive = false;
    };
  }, []);
  if (ok !== false) return null;
  return (
    <p role="status" className="flex items-center gap-1.5 text-[12px] text-[#97A3BF]">
      <span className="h-2 w-2 rounded-full bg-[#E8756C]" aria-hidden />
      {t('nav.backend.down')}
    </p>
  );
}

export function ConversationList({ onNavigate, light = false }: { onNavigate?: () => void; light?: boolean }) {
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
      await deleteSession(s.session_id);
    } catch {
      /* 404: already gone. Either way the list is reloaded. */
    } finally {
      setDeleting(null);
      reloadSessions();
      if (sessionId === s.session_id) navigate('/');
    }
  };

  const muted = light ? 'text-muted' : 'text-[#97A3BF]';
  if (sessionsError)
    return (
      <div className={`px-3 text-[13px] ${muted}`}>
        {t('nav.historyError')}{' '}
        <button type="button" className="underline" onClick={reloadSessions}>
          {t('common.retry')}
        </button>
      </div>
    );
  if (!sessions) return <div className="px-3"><Spinner /></div>;
  if (!sessions.length) return <p className={`px-3 text-[13px] ${muted}`}>{t('nav.noConversations')}</p>;
  return (
    <ul className={light ? '' : 'space-y-0.5'}>
      {sessions.map((s) => (
        <li key={s.session_id} className={`group relative${light ? ' border-t border-[#E3E6EE] first:border-t-0' : ''}`}>
          <NavLink
            to={`/c/${s.session_id}`}
            onClick={onNavigate}
            className={({ isActive }) =>
              light
                ? `m-li ${isActive ? 'bg-canvas' : ''}`
                : `block rounded-lg py-2 pe-9 ps-3 ${isActive ? 'bg-[#223050] text-white' : 'text-[#B5BED2] hover:bg-[#1E2A48] hover:text-white'}`
            }
          >
            <span className={light ? 'grow min-w-0' : ''} style={light ? { paddingInlineEnd: 40 } : undefined}>
              <span dir="auto" className="block truncate text-start text-sm">
                {s.title}
              </span>
              <span className={`block text-[12px] ${muted}`}>
                {fmtDate(s.updated_at)} · {s.turn_count === 1 ? t('nav.turnsOne') : t('nav.turns', { n: s.turn_count })}
              </span>
            </span>
          </NavLink>
          <button
            type="button"
            onClick={() => remove(s)}
            disabled={deleting === s.session_id}
            aria-label={t('nav.deleteConversation', { title: s.title })}
            className={
              light
                ? 'absolute end-2 top-1/2 -translate-y-1/2 rounded-md p-2 text-muted hover:bg-danger-soft hover:text-danger'
                : 'absolute end-1.5 top-2 rounded-md p-1.5 text-[#97A3BF] opacity-0 hover:bg-[#343A48] hover:text-white focus:opacity-100 group-hover:opacity-100'
            }
          >
            <Icon name="trash" size={16} />
          </button>
        </li>
      ))}
    </ul>
  );
}

const ITEMS: Array<{ to: string; key: MessageKey; glyph: keyof typeof GLYPH; end?: boolean }> = [
  { to: '/', key: 'nav.overview', glyph: 'overview', end: true },
  { to: '/plan', key: 'nav.plan', glyph: 'plan' },
  { to: '/progress', key: 'nav.progress', glyph: 'progress' },
  { to: '/record', key: 'nav.record', glyph: 'record' },
  { to: '/cases', key: 'nav.cases', glyph: 'cases' },
];

/** Page title for the phone header, by route. */
function titleKey(pathname: string): MessageKey | null {
  // Home and chat draw their own top bar.
  if (pathname === '/' || pathname.startsWith('/c/')) return null;
  if (pathname.startsWith('/conversations')) return 'nav.conversations';
  if (pathname.startsWith('/plan')) return 'nav.plan';
  if (pathname.startsWith('/progress')) return 'nav.progress';
  if (pathname.startsWith('/record')) return 'nav.record';
  if (pathname.startsWith('/cases')) return 'nav.cases';
  if (pathname.startsWith('/more')) return 'more.title';
  return 'app.name';
}

function Sidebar() {
  const { t, locale } = useI18n();
  const { account, signOut } = useAuth();
  const { summary, extras } = useStudentData();
  const navigate = useNavigate();
  const reg = regulationYear(summary?.regulation);
  const meta = extras?.level ? t('nav.regLevel', { reg, level: levelLabel(extras.level, locale) }) : t('nav.regOnly', { reg });
  const name = account?.display_name ?? extras?.display_name ?? '';
  return (
    <nav className="n2" aria-label={t('nav.main')} lang={locale} style={{ lineHeight: locale === 'ar' ? 1.6 : 1.4 }}>
      <Link to="/" className="n2-brand">
        <Logo variant="dark" size={30} />
        <span>{t('app.name')}</span>
      </Link>
      <Link to="/" state={{ fresh: Date.now() }} className="n2-ask">
        <Glyph d={GLYPH.ask} size={18} />
        <span>{t('nav.ask')}</span>
      </Link>
      <ul>
        {ITEMS.map((item) => (
          <li key={item.to}>
            <NavLink to={item.to} end={item.end} className={({ isActive }) => `n2-i${isActive ? ' on' : ''}`}>
              <Glyph d={GLYPH[item.glyph]} />
              <span>{t(item.key)}</span>
            </NavLink>
          </li>
        ))}
      </ul>
      <section aria-labelledby="conv-heading" className="mt-4 min-h-0 flex-1 overflow-y-auto">
        <div className="n2-sep" />
        <h2 id="conv-heading" className="mb-1.5 px-3 text-[12px] font-semibold text-[#97A3BF]">
          {t('nav.conversations')}
        </h2>
        <ConversationList />
      </section>
      <div className="n2-me">
        <div className="n2-who">
          <span className="n2-av" aria-hidden="true">{initialsOf(name)}</span>
          <span className="min-w-0 flex-1">
            <strong className="truncate">{name}</strong>
            <small>{meta}</small>
          </span>
          <button
            type="button"
            onClick={async () => {
              await signOut();
              navigate('/sign-in');
            }}
            aria-label={t('common.signOut')}
            title={t('common.signOut')}
            className="rounded-md p-1.5 text-[#97A3BF] hover:bg-[#1E2A48] hover:text-white"
          >
            <Icon name="signout" className="rtl:-scale-x-100" />
          </button>
        </div>
        <LangButton />
        <ServiceStatus />
      </div>
    </nav>
  );
}

function BottomTabs() {
  const { t, locale } = useI18n();
  const { pathname } = useLocation();
  const moreActive = ['/record', '/cases', '/import', '/more', '/conversations'].some((p) => pathname.startsWith(p));
  const tabs: Array<{ key: MessageKey; to: string; glyph: keyof typeof GLYPH; on: boolean; ask?: boolean; fresh?: boolean }> = [
    { key: 'tab.overview', to: '/', glyph: 'overview', on: pathname === '/' },
    { key: 'tab.plan', to: '/plan', glyph: 'plan', on: pathname.startsWith('/plan') },
    { key: 'tab.ask', to: '/', glyph: 'ask', on: pathname.startsWith('/c/'), ask: true, fresh: true },
    { key: 'tab.progress', to: '/progress', glyph: 'progress', on: pathname.startsWith('/progress') },
    { key: 'tab.more', to: '/more', glyph: 'more', on: moreActive },
  ];
  return (
    <div className="sticky bottom-0 z-30 lg:hidden">
    <nav className="n2t" aria-label={t('nav.main')} lang={locale}>
      {tabs.map((tab) => (
        <Link
          key={tab.key}
          to={tab.to}
          state={tab.fresh ? { fresh: Date.now() } : undefined}
          className={`${tab.ask ? 'ask' : ''}${tab.on ? ' on' : ''}`.trim()}
          aria-current={tab.on ? 'page' : undefined}
        >
          <span className="ic">
            <Glyph d={GLYPH[tab.glyph]} size={22} />
          </span>
          <span>{t(tab.key)}</span>
        </Link>
      ))}
    </nav>
    </div>
  );
}

export function StudentLayout() {
  const { t } = useI18n();
  const { pathname } = useLocation();
  const heading = titleKey(pathname);
  const summary = useStudentSummary();
  const extras = useProfileExtras();
  const sessions = useSessions(20);
  const reloadSessions = useCallback(() => sessions.reload(), [sessions]);

  const value: StudentData = {
    summary: summary.data,
    summaryError: summary.error,
    reloadSummary: summary.reload,
    reloadRecord: () => {
      summary.reload();
      extras.reload();
    },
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
        <aside className="sticky top-0 hidden h-screen shrink-0 lg:block">
          <Sidebar />
        </aside>
        <div className="flex min-h-screen min-w-0 flex-1 flex-col">
          {heading && (
          <div className="sticky top-0 z-30 lg:hidden">
            <header className="k-top">
              <Logo variant="light" size={30} />
              <span className="ttl">{t(heading)}</span>
              <span className="k-reg">{t('nav.regShort', { reg: regulationYear(value.summary?.regulation) })}</span>
            </header>
          </div>
          )}
          <main id="main" className="flex min-w-0 flex-1 flex-col">
            <Outlet />
          </main>
          <BottomTabs />
        </div>
      </div>
    </StudentDataContext.Provider>
  );
}

export function PageShell({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
  return <div className={`mx-auto w-full ${wide ? 'max-w-6xl' : 'max-w-4xl'} px-4 py-6 sm:px-8 sm:py-10`}>{children}</div>;
}
