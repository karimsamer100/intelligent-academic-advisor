import { Link, Navigate, useNavigate } from 'react-router-dom';
import { useAuth } from '../../auth/AuthProvider';
import { GLYPH, Glyph, initialsOf, useIsDesktop } from '../../components/shell';
import { useStudentData } from '../../components/StudentLayout';
import { Disclaimer } from '../../components/ui';
import { useI18n } from '../../i18n/I18nProvider';
import type { MessageKey } from '../../i18n/en';
import { DASH, levelLabel, programName } from '../../lib/format';

const ITEMS: Array<{ to: string; key: MessageKey; glyph: keyof typeof GLYPH }> = [
  { to: '/conversations', key: 'nav.conversations', glyph: 'ask' },
  { to: '/record', key: 'nav.record', glyph: 'record' },
  { to: '/cases', key: 'nav.cases', glyph: 'cases' },
  { to: '/import', key: 'nav.import', glyph: 'import' },
];

/** Phone-only "More" screen. On desktop the sidebar already holds everything, so go home. */
export function MorePage() {
  const { t, locale, toggleLocale } = useI18n();
  const { account, signOut } = useAuth();
  const { extras, summary } = useStudentData();
  const navigate = useNavigate();
  const desktop = useIsDesktop();
  if (desktop) return <Navigate to="/" replace />;

  const program = programName(summary?.program, locale);
  const level = extras?.level ? t('more.level', { level: levelLabel(extras.level, locale) }) : DASH;
  const meta = [extras?.university_id, program, level].filter(Boolean).join(', ');
  const name = account?.display_name ?? extras?.display_name ?? '';

  return (
    <div className="mx-auto flex w-full max-w-[960px] flex-col gap-3.5 px-4 pb-7 pt-[18px]">
      <section className="k-card k-pad flex items-center gap-3">
        <span className="k-av" style={{ width: 44, height: 44 }} aria-hidden="true">{initialsOf(name)}</span>
        <div className="min-w-0">
          <strong className="block text-base font-semibold">{name}</strong>
          <span className="k-muted k-small">{meta}</span>
        </div>
      </section>
      <nav className="k-card overflow-hidden" aria-label={t('more.title')}>
        {ITEMS.map((item) => (
          <Link key={item.to} to={item.to} className="m-li">
            <span className="ic"><Glyph d={GLYPH[item.glyph]} size={19} /></span>
            <span className="grow">{t(item.key)}</span>
            <span className="chev k-flip"><Glyph d={GLYPH.chev} size={18} stroke={2} /></span>
          </Link>
        ))}
      </nav>
      <nav className="k-card overflow-hidden" aria-label={t('more.settings')}>
        <button type="button" className="m-li w-full border-0 bg-transparent text-start" onClick={toggleLocale} lang={locale === 'ar' ? 'en' : 'ar'}>
          <span className="ic"><Glyph d={GLYPH.globe} size={19} /></span>
          <span className="grow">{t('nav.langSwitch')}</span>
        </button>
        <button
          type="button"
          className="m-li w-full border-0 bg-transparent text-start"
          onClick={async () => {
            await signOut();
            navigate('/sign-in');
          }}
        >
          <span className="ic"><Glyph d={GLYPH.out} size={19} /></span>
          <span className="grow">{t('more.signOut')}</span>
        </button>
      </nav>
      <Disclaimer className="k-guide" />
    </div>
  );
}
