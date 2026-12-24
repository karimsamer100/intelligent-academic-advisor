import { Link } from 'react-router-dom';
import { useAuth } from '../../auth/AuthProvider';
import { useStudentData } from '../../components/StudentLayout';
import { hasNoRecord, HoursDoneNote, ImportCard, PartialRecordNote, ProfileErrorNote, useCountedHours } from '../../components/studentNotes';
import { Glyph } from '../../components/shell';
import { ErrorBlock } from '../../components/ui';
import { useCourseHistory, useMyCases, useOverviewWarning } from '../../data';
import { useAutoRefresh } from '../../hooks/useAutoRefresh';
import { useI18n } from '../../i18n/I18nProvider';
import { initialsOf } from '../../components/shell';
import { trainingCaption } from '../../lib/training';
import { levelLabel, num, programName, regulationYear } from '../../lib/format';
import { recentTermGpas, sparkPoints } from '../../lib/gpa';
import { starterCourses } from '../../lib/starters';

const REG = 'M6 3h9l4 4v14H6zM14 3v5h5M9 13h7M9 17h5';
const WARN = 'M12 4 3 20h18zM12 10v4.5M12 17.5v.01';

function Skeleton() {
  const { t } = useI18n();
  return (
    <div role="status" aria-label={t('home.loading')} className="flex flex-col gap-3.5">
      <div className="o2-sk aa-skel" style={{ height: 76, borderRadius: 14 }} />
      <div className="o2-mets grid-cols-1 lg:[grid-template-columns:1.3fr_1fr_1fr]">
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

/** The Overview: greeting, the advisor's reply, your numbers, and ways to start asking. */
export function OverviewHome({ onAsk, busy }: { onAsk: (q: string) => void; busy: boolean }) {
  const { t, locale, fmtNumber } = useI18n();
  const { summary, summaryError, reloadSummary, extras } = useStudentData();
  const cases = useMyCases();
  useAutoRefresh(cases.refresh);
  const firstName = useAuth().account?.first_name;
  const history = useCourseHistory();
  const warning = useOverviewWarning(locale, extras?.standing_reason);

  const hour = new Date().getHours();
  const hello = hour < 12 ? 'home.hello.morning' : hour < 18 ? 'home.hello.afternoon' : 'home.hello.evening';
  const reply = (cases.data ?? [])
    .filter((c) => c.advisor_reply)
    .sort((a, b) => (b.advisor_reply?.sent_at ?? '').localeCompare(a.advisor_reply?.sent_at ?? ''))[0];

  const isNew = hasNoRecord(summaryError);
  const loading = !summary && !summaryError;
  const credits = summary?.credits;
  const required = credits?.required ?? null;
  const earned = credits?.completed ?? null;
  const { counted, note: countedNote } = useCountedHours();
  const inProg = extras?.credits_in_progress ?? null;
  const pct = (v: number | null) => (v !== null && required ? Math.min(100, (v / required) * 100) : 0);
  const training = extras?.field_training;
  const standing = extras?.academic_standing ?? null;
  const warn = standing === 'WARNING' || standing === 'PROBATION';
  const termGpas = recentTermGpas(history.data ?? []);
  const level = extras?.level ? levelLabel(extras.level, locale) : null;
  const meta = summary && level ? t('home.meta', { program: programName(summary.program, locale), level }) : null;

  const line = extras?.standing_reason?.threshold;
  const gpaQuestion = line ? t('home.gpaQ', { line: fmtNumber(line, 2) }) : t('home.gpaQPlain');

  // Questions about courses this student still has ahead.
  const [first, ...rest] = summary ? starterCourses(summary.regulation, [...summary.passed_courses, ...summary.current_courses], locale) : [];
  const suggestions = [
    ...(first ? [{ title: t('home.sug1.t'), q: t('home.sug1.q', { course: first }) }] : []),
    ...(rest.length > 1 ? [{ title: t('home.sug2.t'), q: t('home.sug2.q', { list: rest.slice(0, 3).join(locale === 'ar' ? '، ' : ', ') }) }] : []),
    { title: t('home.sug3.t'), q: t('home.sug3.q') },
    { title: t('home.sug4.t'), q: t('home.sug4.q') },
  ];

  const legend = [
    t('home.earned', { n: num(earned, fmtNumber) }),
    // The SIS record has no current-term courses: leave the part out rather than show a dash.
    inProg !== null ? t('home.inProg', { n: fmtNumber(inProg) }) : null,
    t('home.total', { n: num(required, fmtNumber) }),
  ]
    .filter(Boolean)
    .join(' · ');
  const trainingText = trainingCaption(t, fmtNumber, training, earned);
  const weeksDone = training?.weeks_completed ?? null;
  const weeksTotal = training?.weeks_required ?? null;

  return (
    <div className="o2-home gap-4 px-4 pb-5 pt-[18px] lg:gap-5 lg:px-10 lg:pb-6 lg:pt-8">
      <section className="o2-hello">
        <div className="min-w-0 flex-1">
          <h1 className="text-2xl lg:text-[30px]">{firstName ? t(isNew ? 'home.hello.plain' : hello, { name: firstName }) : t('home.greetingNoName')}</h1>
          {meta && <p>{meta}</p>}
        </div>
        {summary && (
          <span className="o2-reg">
            <Glyph d={REG} size={14} stroke={1.8} />
            <span>{t('nav.regShort', { reg: regulationYear(summary.regulation) })}</span>
          </span>
        )}
      </section>

      {reply?.advisor_reply && (
        <Link to={`/cases/${reply.case_id}`} className="o2-reply no-underline">
          <span className="o2-av" aria-hidden="true">{initialsOf(reply.advisor_reply.advisor_name)}</span>
          <span className="rt">
            <strong>{t('home.replyT', { name: reply.advisor_reply.advisor_name })}</strong>
            <span aria-hidden="true"> · </span>
            <span className="q" dir="auto">{reply.issue}</span>
          </span>
          <span className="o2-lnk">{t('home.replyA')}</span>
        </Link>
      )}

      <ProfileErrorNote />
      <PartialRecordNote />
      {isNew ? (
        <ImportCard />
      ) : summaryError && !summary ? (
        <ErrorBlock error={summaryError} onRetry={reloadSummary} />
      ) : loading ? (
        <Skeleton />
      ) : (
        <>
          <section className="o2-mets grid-cols-1 lg:[grid-template-columns:1.3fr_1fr_1fr]" aria-label={t('home.metsLabel')}>
            <article className="o2-m">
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
                <i style={{ width: `${pct(counted)}%`, background: '#5A3B66' }} />
                <i style={{ width: `${pct(inProg)}%`, background: '#D6C7DD', borderInlineStart: '2px solid #FFFFFF' }} />
              </div>
              <p className="o2-cap" title={legend}>{legend}</p>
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
                    <i key={i} style={i < (weeksDone ?? 0) ? { background: '#5A3B66', boxShadow: 'inset 0 0 0 1px #5A3B66' } : { background: '#FFFFFF', boxShadow: 'inset 0 0 0 1px #BBC3D5' }} />
                  ))}
                </div>
              )}
              <p className="o2-cap" title={trainingText}>{trainingText}</p>
            </article>

            <article className={`o2-m${warn ? ' o2-warn' : ''}`}>
              <h3 style={{ color: warn ? '#7A2A23' : undefined }}>{t('home.mGpa')}</h3>
              <div className="o2-num">
                <strong className="o2-n" style={{ color: warn ? '#A62D24' : undefined }}>{num(extras?.gpa, (v) => fmtNumber(v, 2))}</strong>
                <span style={{ color: warn ? '#7A2A23' : undefined }}>{t('home.of4')}</span>
              </div>
              {!warn && termGpas.length > 1 && (
                <>
                  <svg width="100%" height="16" viewBox="0 0 200 30" preserveAspectRatio="none" role="img" aria-label={t('home.trendLabel', { n: termGpas.length, list: termGpas.map((v) => fmtNumber(v, 2)).join(locale === 'ar' ? '، ' : ', ') })} style={{ display: 'block' }}>
                    <title>{t('home.trendCap', { n: termGpas.length })}</title>
                    <polyline points={sparkPoints(termGpas, locale === 'ar')} fill="none" stroke="#223050" strokeWidth="1.6" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
                  </svg>
                </>
              )}
              {warn && (
                <>
                  <p className="o2-st" style={{ color: '#A62D24' }}>
                    <span style={{ color: '#C0362C', display: 'inline-flex' }}><Glyph d={WARN} size={16} stroke={2} /></span>
                    {t(`standing.${standing}`)}
                  </p>
                  {warning.data?.reason && <p className="o2-cap" style={{ color: '#353B49', whiteSpace: 'normal' }}>{warning.data.reason}</p>}
                  <Link
                    to="/cases/ask"
                    state={{ ask: gpaQuestion }}
                    className="o2-btn2 no-underline"
                    style={{ alignSelf: 'flex-start', borderColor: '#C0362C', color: '#A62D24', minHeight: 44, fontWeight: 600 }}
                  >
                    {t('home.warnCta')}
                  </Link>
                </>
              )}
            </article>
          </section>
          {countedNote && <p className="o2-cap" style={{ color: '#353B49' }}>{countedNote}</p>}
          <HoursDoneNote />
          <p className="o2-cap">{t('progress.calcNote')}</p>
        </>
      )}

      {!isNew && <section className="o2-sec" aria-labelledby="ask-h">
        <h2 id="ask-h">{t('home.askTitle')}</h2>
        <p>{t('home.askSub')}</p>
        <div className="o2-sugs grid-cols-1 sm:grid-cols-2">
          {suggestions.map(({ title, q }) => (
            <button key={title} type="button" disabled={busy || loading} onClick={() => onAsk(q)} className="o2-sug disabled:opacity-60">
              <strong className="o2-st2">{title}</strong>
              <span dir="auto">{q}</span>
            </button>
          ))}
        </div>
      </section>}
    </div>
  );
}
