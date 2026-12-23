import type { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { useStudentData } from './StudentLayout';
import { Glyph } from './shell';
import { useI18n } from '../i18n/I18nProvider';
import { regulationYear } from '../lib/format';

const DOC = 'M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h5';

/**
 * The v2 page frame: heading + regulation chip, optional right-hand panel on
 * desktop (the same panel flows under the content on a phone).
 */
export function Screen({
  title,
  sub,
  actions,
  side,
  sideMobile = true,
  bar,
  children,
}: {
  title: string;
  sub?: ReactNode;
  actions?: ReactNode;
  side?: ReactNode;
  /** Show the side panel under the content on a phone (default). */
  sideMobile?: boolean;
  /** Phone-only bar pinned above the bottom tabs. */
  bar?: ReactNode;
  children: ReactNode;
}) {
  const { t } = useI18n();
  const { summary } = useStudentData();
  return (
    <div className="k-body">
      <div className="k-scroll">
        <div className={`k-in gap-3.5 px-4 pb-7 pt-[18px] lg:gap-[18px] lg:px-10 lg:pb-10 lg:pt-8 ${bar ? 'pb-28' : ''}`} style={{ maxWidth: 960 }}>
          <section className="k-h">
            <div className="min-w-0 flex-[1_1_240px]">
              <h1 className="text-2xl lg:text-[30px]">{title}</h1>
              {sub && <p>{sub}</p>}
            </div>
            <span className="flex shrink-0 items-center gap-2.5">
              {summary && <span className="max-lg:hidden"><span className="k-reg">
                <Glyph d={DOC} size={14} stroke={1.8} />
                <span>{t('nav.regShort', { reg: regulationYear(summary.regulation) })}</span>
              </span></span>}
              {actions}
            </span>
          </section>
          {children}
          {side && sideMobile && <div className="flex flex-col gap-3.5 lg:hidden">{side}</div>}
        </div>
        {bar && <div className="fixed inset-x-0 bottom-[66px] z-10 lg:hidden">{bar}</div>}
      </div>
      {side && (
        <div className="hidden lg:flex">
          <aside className="k-side flex-1" aria-label={title} style={{ width: 340, padding: '28px 24px', gap: 18 }}>
            {side}
          </aside>
        </div>
      )}
    </div>
  );
}

export function EmptyCard({
  glyph,
  title,
  text,
  cta,
  to,
  alert = false,
  state,
  onClick,
}: {
  glyph: string;
  title: string;
  text: string;
  cta: string;
  to?: string;
  alert?: boolean;
  state?: unknown;
  onClick?: () => void;
}) {
  return (
    <section className={`k-card k-empty${alert ? ' k-alert' : ''}`} role={alert ? 'alert' : undefined}>
      <span className="k-badge" style={alert ? { color: '#C0362C' } : undefined}>
        <Glyph d={glyph} size={22} stroke={2} />
      </span>
      <h2>{title}</h2>
      <p>{text}</p>
      {to ? (
        <Link className="k-btn" to={to} state={state}>
          {cta}
        </Link>
      ) : (
        <button type="button" className="k-btn2" onClick={onClick}>
          {cta}
        </button>
      )}
    </section>
  );
}

export const SCREEN_ICONS = {
  download: 'M12 4v11M7 10l5 5 5-5M5 20h14',
  retry: 'M4 12a8 8 0 1 0 2.5-5.8M4 4v4h4',
  warn: 'M12 4 3 20h18zM12 10v4.5M12 17.5v.01',
  check: 'M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18M8 12.5l2.6 2.5L16 9.5',
  x: 'M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18M9 9l6 6M15 9l-6 6',
  flag: 'M5 21V4M5 4h11l-2 4 2 4H5',
  clock: 'M12 3a9 9 0 1 1 0 18a9 9 0 1 1 0-18M12 7v5l3 2',
  doc: DOC,
  record: 'M5 4h14v16H5zM8.5 9h7M8.5 13h7M8.5 17h4',
  plan: 'M4 6h16v14H4zM4 10h16M9 3v4M15 3v4M8 14h3M13 14h3M8 17h3',
  chev: 'M9 6l6 6-6 6',
  lock: 'M6 11h12v9H6zM8.5 11V8a3.5 3.5 0 0 1 7 0v3',
  person: 'M12 4.5a3.5 3.5 0 1 1 0 7a3.5 3.5 0 1 1 0-7M5 20c.8-3.6 3.6-5.5 7-5.5s6.2 1.9 7 5.5',
  chat: 'M5 5h14v10h-9l-4 4v-4H5z',
  back: 'M15 6l-6 6 6 6',
} as const;
