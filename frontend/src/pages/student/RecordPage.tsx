import { Link } from 'react-router-dom';
import type { CourseAttemptStatus } from '../../api';
import { EmptyCard, SCREEN_ICONS, Screen } from '../../components/screen';
import { Glyph, useIsDesktop } from '../../components/shell';
import { useStudentData } from '../../components/StudentLayout';
import { hasNoRecord, HoursDifference, ImportCard, PartialRecordNote, ProfileErrorNote } from '../../components/studentNotes';
import { useCourseHistory } from '../../data';
import { useI18n } from '../../i18n/I18nProvider';
import { DASH, latinDigits, levelLabel, num } from '../../lib/format';

const GRADE_COLOR: Record<CourseAttemptStatus, string> = { PASSED: '#162139', FAILED: '#A62D24', IN_PROGRESS: '#5A657D', WITHDRAWN: '#7F4A00' };

/** Status word (with an icon) for attempts that have no passing grade. */
function StatusChip({ status }: { status: CourseAttemptStatus }) {
  const { t } = useI18n();
  if (status === 'PASSED') return null;
  const tone =
    status === 'FAILED'
      ? { fg: '#A62D24', bg: '#FBEDEB', line: '#E9BDB7', d: SCREEN_ICONS.x }
      : status === 'WITHDRAWN'
        ? { fg: '#7F4A00', bg: '#FBF1E1', line: '#E7CB9D', d: SCREEN_ICONS.flag }
        : { fg: '#353B49', bg: '#ECEEF3', line: '#D2D7E3', d: SCREEN_ICONS.clock };
  return (
    <span className="o2-chip" style={{ color: tone.fg, background: tone.bg, borderColor: tone.line }}>
      <Glyph d={tone.d} size={13} stroke={2} />
      {status === 'IN_PROGRESS' ? t('rec.inProg') : t(`history.${status}`)}
    </span>
  );
}

export function RecordPage() {
  const { t, locale, fmtNumber } = useI18n();
  const { summary, extras } = useStudentData();
  const history = useCourseHistory();
  const desktop = useIsDesktop();
  const again = (
    <Link to="/import" className="k-btn2" style={{ minHeight: 40 }}>
      <Glyph d={SCREEN_ICONS.download} size={16} stroke={2} />
      <span>{t('rec.again')}</span>
    </Link>
  );

  if (hasNoRecord(history.error))
    return (
      <Screen title={t('rec.title')} sub={t('rec.sub')}>
        <ImportCard />
      </Screen>
    );
  if (history.error != null && !history.data)
    return (
      <Screen title={t('rec.title')} actions={again}>
        <EmptyCard alert glyph={SCREEN_ICONS.warn} title={t('rec.errT')} text={t('rec.errP')} cta={t('rec.errCta')} onClick={history.reload} />
      </Screen>
    );
  if (!history.data)
    return (
      <Screen title={t('rec.title')} actions={again}>
        <div role="status" aria-label={t('common.loading')} className="k-card k-pad flex flex-col gap-3">
          <span className="k-sk aa-skel" style={{ width: '40%', height: 14 }} />
          <span className="k-sk aa-skel" style={{ width: '100%', height: 40 }} />
          <span className="k-sk aa-skel" style={{ width: '100%', height: 40 }} />
        </div>
      </Screen>
    );
  if (history.data.length === 0)
    return (
      <Screen title={t('rec.title')} sub={t('rec.sub')}>
        <EmptyCard glyph={SCREEN_ICONS.download} title={t('rec.emptyT')} text={t('rec.emptyP')} cta={t('rec.emptyCta')} to="/import" />
      </Screen>
    );

  const terms = history.data;
  const current = terms.find((tm) => tm.courses.some((c) => c.status === 'IN_PROGRESS'));
  const termName = (tm: (typeof terms)[number]) => (locale === 'ar' ? latinDigits(tm.label_ar) : tm.label_en);
  const facts: Array<{ label: string; value: string; why: string; text?: boolean }> = [
    { label: t('rec.gpa'), value: num(extras?.gpa, (v) => fmtNumber(v, 2)), why: '' },
    {
      label: t('rec.earned'),
      value: num(summary?.credits.completed ?? null, fmtNumber),
      why: summary?.credits.required != null ? t('rec.earnedWhy', { total: fmtNumber(summary.credits.required) }) : '',
    },
    ...(current
      ? [{ label: t('rec.termGpaLabel', { term: termName(current) }), value: num(current.term_gpa, (v) => fmtNumber(v, 2)), why: current.term_gpa === null ? t('rec.termGpaWhy') : '' }]
      : []),
    { label: t('rec.lvl'), value: extras?.level ? levelLabel(extras.level, locale) : DASH, why: '', text: true },
  ];

  return (
    <Screen title={t('rec.title')} sub={t('rec.sub')} actions={again}>
      <ProfileErrorNote />
      <PartialRecordNote />
      <section className="k-card" aria-label={t('rec.sumLabel')}>
        <div className="k-facts grid-cols-2 lg:[grid-template-columns:repeat(4,1fr)]">
          {facts.map((f, i) => (
            <div key={f.label} className="k-fact" style={i % 2 === 0 ? { borderInlineStartWidth: 0 } : undefined}>
              <p className="k-lab">{f.label}</p>
              <strong className={f.text ? 'k-n2 k-n2-t' : 'k-n2'}>{f.value}</strong>
              {f.why && <p className="k-why">{f.why}</p>}
            </div>
          ))}
        </div>
      </section>

      {terms.map((tm) => {
        const hours = tm.courses.reduce((s, c) => s + c.credits, 0);
        const isCurrent = tm === current;
        const meta = [
          t('imp.terms', { n: fmtNumber(tm.courses.length) }),
          t('pl.hours', { n: fmtNumber(hours) }),
          tm.term_gpa !== null ? `${t('history.termGpa')} ${fmtNumber(tm.term_gpa, 2)}` : null,
        ]
          .filter(Boolean)
          .join(locale === 'ar' ? '، ' : ' · ');
        return (
          <section key={tm.term_id} className={`k-card r-term${desktop ? '' : ' r-mob'}`} aria-label={termName(tm)}>
            <div className="r-th">
              <h2>{termName(tm)}</h2>
              {isCurrent && <span className="k-tag">{t('rec.current')}</span>}
              <span className="sp" />
              <span className="m">{meta}</span>
            </div>
            <div className="r-row hd" aria-hidden="true">
              <span>{t('rec.code')}</span>
              <span>{t('rec.course')}</span>
              <span style={{ textAlign: 'end' }}>{t('rec.hours')}</span>
              <span style={{ textAlign: 'end' }}>{t('rec.grade')}</span>
            </div>
            {tm.courses.map((c) => (
              <div key={c.code} className="r-row">
                <span className="c" dir="ltr">{c.code}</span>
                <span className="nm" dir="auto">{locale === 'ar' && c.name_ar?.trim() ? latinDigits(c.name_ar) : c.name_en || c.code}</span>
                <span className="e">{latinDigits(fmtNumber(c.credits))}</span>
                <span className="g" style={{ color: GRADE_COLOR[c.status] }}>
                  {c.grade ? <span dir="ltr">{c.grade}</span> : c.status === 'PASSED' ? DASH : <StatusChip status={c.status} />}
                  {c.grade && c.status !== 'PASSED' && <StatusChip status={c.status} />}
                </span>
              </div>
            ))}
          </section>
        );
      })}
      <HoursDifference />
      <p className="k-guide">{t('imp.unverified')} {t('rec.foot')}</p>
    </Screen>
  );
}
