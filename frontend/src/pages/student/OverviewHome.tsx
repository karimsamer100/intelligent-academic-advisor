import { Link } from 'react-router-dom';
import { useStudentData } from '../../components/StudentLayout';
import { Glyph } from '../../components/shell';
import { ErrorBlock } from '../../components/ui';
import { useCourseHistory, useMyCases, useOverviewWarning } from '../../data';
import { useI18n } from '../../i18n/I18nProvider';
import type { MessageKey } from '../../i18n/en';
import { initialsOf } from '../../components/shell';
import { trainingCaption } from '../../lib/training';
import { levelLabel, num, programName, regulationYear } from '../../lib/format';

const REG = 'M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h5';
const WARN = 'M12 4 3 20h18zM12 10v4.5M12 17.5v.01';
const SUGGESTIONS: Array<[MessageKey, MessageKey]> = [
  ['home.sug1.t', 'home.sug1.q'],
  ['home.sug2.t', 'home.sug2.q'],
  ['home.sug3.t', 'home.sug3.q'],
  ['home.sug4.t', 'home.sug4.q'],
];

function Skeleton() {
  const { t } = useI18n();
  return (
    <div role="status" aria-label={t('home.loading')} className="flex flex-col gap-3.5">
      <div className="o2-sk aa-skel" style={{ height: 76, borderRadius: 14 }} />
      <div className="o2-mets grid-cols-2 lg:[grid-template-columns:1.3fr_1fr_1fr]">
        {[0, 1, 2].map((i) => (
          <div key={i} className="o2-m">
            <span className="o2-sk aa-skel" style={{ width: '50%', height: 12 }} />
            <span className="o2-sk aa-skel" style={{ width: '40%', height: 34 }} />
            <span className="o2-sk aa-skel" style={{ height: 10 }} />
          </div>
        ))}
      </div>
      <p className="o2-cap text-center">{t('home.loading')}</p>
    </div>
  );
}

/** Spark points for the last terms' GPA, x flipped in Arabic so time still reads in reading order. */
function sparkPoints(values: number[], rtl: boolean): string {
  const step = values.length > 1 ? 200 / (values.length - 1) : 0;
  return values
    .map((v, i) => {
      const x = i * step;
      const y = Math.min(28, Math.max(2, 28 - ((v - 2.2) / 1.0) * 24));
      return `${rtl ? 200 - x : x},${y.toFixed(1)}`;
    })
    .join(' ');
}

/** The Overview: greeting, the advisor's reply, your numbers, and ways to start asking. */
export function OverviewHome({ onAsk, busy }: { onAsk: (q: string) => void; busy: boolean }) {
  const { t, tIn, locale, fmtNumber, fmtDate } = useI18n();
  const { summary, summaryError, reloadSummary, extras } = useStudentData();
  const cases = useMyCases();
  const history = useCourseHistory();
  const warning = useOverviewWarning(locale);

  const hour = new Date().getHours();
  const hello = hour < 12 ? 'home.hello.morning' : hour < 18 ? 'home.hello.afternoon' : 'home.hello.evening';
  const reply = (cases.data ?? [])
    .filter((c) => c.advisor_reply)
    .sort((a, b) => (b.advisor_reply?.sent_at ?? '').localeCompare(a.advisor_reply?.sent_at ?? ''))[0];

  const loading = !summary && !summaryError;
  const credits = summary?.credits;
  const required = credits?.required ?? null;
  const earned = credits?.completed ?? null;
  const inProg = extras?.credits_in_progress ?? null;
  const pct = (v: number | null) => (v !== null && required ? Math.min(100, (v / required) * 100) : 0);
  const training = extras?.field_training;
  const standing = extras?.academic_standing ?? null;
  const warn = standing === 'WARNING' || standing === 'PROBATION';
  const termGpas = (history.data ?? []).map((h) => h.term_gpa).filter((v): v is number => v !== null).slice(-5);
  const level = extras?.level ? levelLabel(extras.level, locale) : null;
  const meta = summary && level ? t('home.meta', { program: programName(summary.program, locale), level }) : null;

  const trainingText = trainingCaption(t, fmtNumber, training, earned);
  const weeksDone = training?.weeks_completed ?? null;
  const weeksTotal = training?.weeks_required ?? null;

  return (
    <div className="o2-home gap-4 px-4 pb-5 pt-[18px] lg:gap-5 lg:px-10 lg:pb-6 lg:pt-8">
      <section className="o2-hello">
        <div className="min-w-0 flex-1">
          <h1 className="text-2xl lg:text-[30px]">{extras ? t(hello, { name: extras.first_name }) : t('home.greetingNoName')}</h1>
          {meta && <p>{meta}</p>}
        </div>
        <span className="o2-reg">
          <Glyph d={REG} size={14} stroke={1.8} />
          <span>{t('nav.regShort', { reg: regulationYear(summary?.regulation) })}</span>
        </span>
      </section>

      {summaryError ? (
        <ErrorBlock error={summaryError} onRetry={reloadSummary} />
      ) : loading ? (
        <Skeleton />
      ) : (
        <>
          {reply?.advisor_reply && (
            <Link to="/cases" className="o2-reply no-underline">
              <span className="o2-av" aria-hidden="true">{initialsOf(reply.advisor_reply.advisor_name)}</span>
              <span className="rt">
                <strong>{t('home.replyT', { name: reply.advisor_reply.advisor_name })}</strong>
                <small dir="auto" className="truncate">
                  {reply.issue} · {fmtDate(reply.advisor_reply.sent_at)}
                </small>
                <p dir="auto">{reply.advisor_reply.text}</p>
              </span>
              <span className="o2-lnk">{t('home.replyA')}</span>
            </Link>
          )}

          <section className="o2-mets grid-cols-2 lg:[grid-template-columns:1.3fr_1fr_1fr]" aria-label={t('home.metsLabel')}>
            <article className="o2-m col-span-2 lg:col-auto">
              <h3>{t('home.mCredits')}</h3>
              <div className="o2-num">
                <strong className="o2-n">{num(credits?.remaining ?? null, fmtNumber)}</strong>
                <span>{t('home.toGo')}</span>
              </div>
              <div
                className="o2-bar"
                role="img"
                aria-label={
                  earned !== null && required !== null
                    ? inProg !== null
                      ? t('home.barLabelProg', { done: fmtNumber(earned), total: fmtNumber(required), prog: fmtNumber(inProg) })
                      : t('home.barLabel', { done: fmtNumber(earned), total: fmtNumber(required) })
                    : t('common.unavailable')
                }
              >
                <i style={{ width: `${pct(earned)}%`, background: '#5A3B66' }} />
                <i style={{ width: `${pct(inProg)}%`, background: '#D6C7DD', borderInlineStart: '2px solid #FFFFFF' }} />
              </div>
              <div className="o2-leg">
                <span><i style={{ background: '#5A3B66', boxShadow: 'inset 0 0 0 1px #5A3B66' }} />{t('home.earned', { n: num(earned, fmtNumber) })}</span>
                <span><i style={{ background: '#D6C7DD', boxShadow: 'inset 0 0 0 1px #B5A7BA' }} />{t('home.inProg', { n: num(inProg, fmtNumber) })}</span>
                <span><i style={{ background: '#ECECE9', boxShadow: 'inset 0 0 0 1px #C9CAC5' }} />{t('home.total', { n: num(required, fmtNumber) })}</span>
              </div>
            </article>

            <article className="o2-m">
              <h3>{t('home.mTraining')}</h3>
              <div className="o2-num">
                <strong className="o2-n">{num(weeksDone, fmtNumber)}</strong>
                <span>{weeksTotal !== null ? t('home.weeksUnit', { n: fmtNumber(weeksTotal) }) : ''}</span>
              </div>
              {weeksTotal !== null && weeksTotal > 0 && (
                <div
                  className="o2-weeks"
                  role="img"
                  aria-label={t('home.weeksLabel', { done: num(weeksDone, fmtNumber), total: fmtNumber(weeksTotal) })}
                  style={{ gridTemplateColumns: `repeat(${Math.min(weeksTotal, 12)}, minmax(0, 1fr))` }}
                >
                  {Array.from({ length: Math.min(weeksTotal, 12) }, (_, i) => (
                    <i key={i} style={i < (weeksDone ?? 0) ? { background: '#5A3B66', boxShadow: 'inset 0 0 0 1px #5A3B66' } : { background: '#FFFFFF', boxShadow: 'inset 0 0 0 1px #C9CAC5' }} />
                  ))}
                </div>
              )}
              <p className="o2-cap">{trainingText}</p>
            </article>

            <article className={`o2-m${warn ? ' o2-warn' : ''}`}>
              <h3 style={{ color: warn ? '#7A2A23' : undefined }}>{t('home.mGpa')}</h3>
              <div className="o2-num">
                <strong className="o2-n" style={{ color: warn ? '#A62D24' : undefined }}>{num(extras?.gpa, (v) => fmtNumber(v, 2))}</strong>
                <span style={{ color: warn ? '#7A2A23' : undefined }}>{t('home.of4')}</span>
              </div>
              {!warn && termGpas.length > 1 && (
                <>
                  <svg width="100%" height="30" viewBox="0 0 200 30" preserveAspectRatio="none" role="img" aria-label={t('home.trendLabel', { n: termGpas.length, list: termGpas.map((v) => fmtNumber(v, 2)).join(locale === 'ar' ? '، ' : ', ') })} style={{ display: 'block' }}>
                    <polyline points={sparkPoints(termGpas, locale === 'ar')} fill="none" stroke="#2B2E33" strokeWidth="1.6" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
                  </svg>
                  <p className="o2-cap" style={{ marginTop: -6 }}>{t('home.trendCap', { n: termGpas.length })}</p>
                </>
              )}
              {warn && (
                <>
                  <p className="o2-st" style={{ color: '#A62D24' }}>
                    <span style={{ color: '#C0362C', display: 'inline-flex' }}><Glyph d={WARN} size={16} stroke={2} /></span>
                    {t(`standing.${standing}`)}
                  </p>
                  {warning.data?.reason && <p className="o2-cap" style={{ color: '#3B3E43' }}>{warning.data.reason}</p>}
                  <button
                    type="button"
                    className="o2-btn2"
                    disabled={busy}
                    onClick={() => onAsk(tIn(locale, 'home.gpaQ'))}
                    style={{ alignSelf: 'flex-start', borderColor: '#C0362C', color: '#A62D24', minHeight: 40, fontWeight: 600 }}
                  >
                    {t('home.warnCta')}
                  </button>
                </>
              )}
            </article>
          </section>
          <p dir="auto" className="o2-cap text-start">{summary?.notice}</p>
        </>
      )}

      <section className="o2-sec" aria-labelledby="ask-h">
        <h2 id="ask-h">{t('home.askTitle')}</h2>
        <p>{t('home.askSub')}</p>
        <div className="o2-sugs grid-cols-1 lg:grid-cols-2">
          {SUGGESTIONS.map(([title, q], i) => (
            <button key={q} type="button" disabled={busy} onClick={() => onAsk(t(q))} className={`o2-sug disabled:opacity-60${i === 3 ? ' max-lg:hidden' : ''}`}>
              <strong className="o2-st2">{t(title)}</strong>
              <span dir="auto">{t(q)}</span>
            </button>
          ))}
        </div>
      </section>
    </div>
  );
}
