import { Link } from 'react-router-dom';
import { EmptyCard, SCREEN_ICONS, Screen } from '../../components/screen';
import { Glyph } from '../../components/shell';
import { useStudentData } from '../../components/StudentLayout';
import { hasNoRecord, HoursDifference, HoursDoneNote, ImportCard, PartialRecordNote, useCountedHours } from '../../components/studentNotes';
import { ErrorBlock } from '../../components/ui';
import { useDegreeRequirements } from '../../data';
import { useI18n } from '../../i18n/I18nProvider';
import { ltr, num, programName, regulationYear } from '../../lib/format';
import { trainingCaption } from '../../lib/training';

const STEP_ICONS = [SCREEN_ICONS.plan, SCREEN_ICONS.clock, SCREEN_ICONS.flag];

function Skeleton() {
  const { t } = useI18n();
  return (
    <>
      <div role="status" aria-label={t('dp.loading')} className="k-card k-pad flex flex-col gap-3.5">
        <span className="k-sk aa-skel" style={{ width: 140, height: 13 }} />
        <span className="k-sk aa-skel" style={{ width: 220, height: 36 }} />
        <span className="k-sk aa-skel" style={{ width: '100%', height: 10 }} />
      </div>
      <div className="k-card">
        {['60%', '45%', '70%', '50%'].map((w) => (
          <div key={w} className="g-grp">
            <span className="k-sk aa-skel" style={{ width: w, height: 14 }} />
            <span className="k-sk aa-skel" style={{ width: 60, height: 14 }} />
            <span className="k-sk aa-skel bar" style={{ height: 6 }} />
          </div>
        ))}
      </div>
      <p className="k-guide text-center">{t('dp.loading')}</p>
    </>
  );
}

export function ProgressPage() {
  const { t, locale, fmtNumber } = useI18n();
  const { summary, summaryError, reloadSummary, extras } = useStudentData();
  const req = useDegreeRequirements(locale);
  const { counted, note: countedNote } = useCountedHours();

  if (hasNoRecord(summaryError))
    return (
      <Screen title={t('dp.title')}>
        <ImportCard />
      </Screen>
    );
  if (summaryError && !summary)
    return (
      <Screen title={t('dp.title')}>
        <ErrorBlock error={summaryError} onRetry={reloadSummary} />
      </Screen>
    );
  if (!summary)
    return (
      <Screen title={t('dp.title')}>
        <Skeleton />
      </Screen>
    );

  const reg = regulationYear(summary.regulation);
  const { credits, degree_audit: audit } = summary;
  const required = credits.required;
  const earned = credits.completed;
  const inProg = extras?.credits_in_progress ?? null;
  const pct = (v: number | null) => (v !== null && required ? Math.min(100, (v / required) * 100) : 0);
  const left = credits.remaining ?? (required !== null && earned !== null ? required - earned : null);
  const notStarted = left !== null ? Math.max(0, left - (inProg ?? 0)) : null;
  const training = extras?.field_training;
  const weeksDone = training?.weeks_completed ?? null;
  const weeksTotal = training?.weeks_required ?? null;
  const sub = t('dp.sub', { program: programName(summary.program, locale), reg });
  const empty = earned === null && summary.passed_courses_count === 0;

  const side = (
    <>
      <h2 className="k-sec">{t('dp.nextT')}</h2>
      {req.loading ? null : req.data ? (
        <ul className="g-next">
          {req.data.nextSteps.map((n, i) => (
            <li key={n.title}>
              <span className="ic"><Glyph d={STEP_ICONS[i % STEP_ICONS.length]} size={18} /></span>
              <div>
                <strong>{n.title}</strong>
                <p>{n.text}</p>
              </div>
            </li>
          ))}
        </ul>
      ) : (
        <p className="k-small k-muted">{t('dp.nextUnavailable')}</p>
      )}
      <div className="flex flex-col gap-2">
        <Link className="k-btn" to="/plan">{t('dp.planCta')}</Link>
        <Link className="k-btn2" to="/" state={{ fresh: Date.now(), ask: t('progress.askQuestion') }}>{t('dp.askCta')}</Link>
      </div>
      <p className="k-guide">{t('app.disclaimer')}</p>
    </>
  );

  if (empty)
    return (
      <Screen title={t('dp.title')} sub={sub}>
        <EmptyCard glyph={SCREEN_ICONS.download} title={t('dp.emptyT')} text={t('dp.emptyP')} cta={t('dp.emptyCta')} to="/import" />
      </Screen>
    );

  return (
    <Screen title={t('dp.title')} sub={sub} side={side}>
      <PartialRecordNote />
      <section className="k-card" aria-labelledby="g-cr">
        <div className="k-pad flex flex-col gap-3">
          <p className="k-lab" id="g-cr">{t('dp.credits')}</p>
          <div className="k-big">
            <strong className="k-n">{num(earned, fmtNumber)}</strong>
            <span>{t('dp.ofTotal', { total: num(required, fmtNumber) })}</span>
          </div>
          <div
            className="k-bar"
            role="img"
            aria-label={
              earned !== null && required !== null
                ? inProg !== null
                  ? t('home.barLabelProg', { done: fmtNumber(earned), total: fmtNumber(required), prog: fmtNumber(inProg) })
                  : t('home.barLabel', { done: fmtNumber(earned), total: fmtNumber(required) })
                : t('common.unavailable')
            }
          >
            <i className="e" style={{ width: `${pct(counted)}%` }} />
            <i className="p" style={{ width: `${pct(inProg)}%` }} />
          </div>
          <div className="k-leg">
            <span><i style={{ background: '#5A3B66' }} />{t('dp.lEarned', { n: num(earned, fmtNumber) })}</span>
            {inProg !== null && <span><i style={{ background: '#D6C7DD' }} />{t('dp.lTerm', { n: fmtNumber(inProg) })}</span>}
            <span><i style={{ background: '#E3E6EE', boxShadow: 'inset 0 0 0 1px #D2D7E3' }} />{t('dp.lLeft', { n: num(notStarted, fmtNumber) })}</span>
          </div>
          {countedNote && <p className="k-small" style={{ margin: 0 }}>{countedNote}</p>}
          <HoursDoneNote />
          <HoursDifference />
          <p className="k-why">{t('progress.calcNote')}</p>
        </div>
      </section>

      <section className="k-card" aria-labelledby="g-req">
        <div className="k-ch">
          <h2 id="g-req">{t('dp.reqT')}</h2>
          <span className="sp" />
          <small>{t('dp.reqHint', { reg })}</small>
        </div>
        {req.loading ? (
          <div role="status" aria-label={t('dp.loading')}>
            {['60%', '45%', '70%'].map((w) => (
              <div key={w} className="g-grp">
                <span className="k-sk aa-skel" style={{ width: w, height: 14 }} />
                <span className="k-sk aa-skel" style={{ width: 60, height: 14 }} />
                <span className="k-sk aa-skel bar" style={{ height: 6 }} />
              </div>
            ))}
          </div>
        ) : req.data ? (
          req.data.groups.map((g) => (
            <div key={g.id} className="g-grp">
              <span className="nm">{g.name}</span>
              <span className="ct">
                <strong style={{ fontWeight: 600 }}>{fmtNumber(g.earned)}</strong>{' '}
                <span className="k-muted">
                  {g.required !== null ? t('common.of', { a: '', b: fmtNumber(g.required) }).trim() : ''}
                  {g.unit ? ` ${t(g.unit === 'courses' ? 'dp.unit.courses' : 'dp.unit.credits', { n: g.required ?? g.earned })}` : ''}
                </span>
              </span>
              {g.required !== null && (
                <div
                  className="k-bar thin bar"
                  role="img"
                  aria-label={`${t('dp.lEarned', { n: fmtNumber(g.earned) })}, ${t('dp.lTerm', { n: fmtNumber(g.inProgress) })}, ${fmtNumber(g.required)}`}
                >
                  <i className="e" style={{ width: `${g.required ? Math.min(100, (g.earned / g.required) * 100) : 0}%` }} />
                  <i className="p" style={{ width: `${g.required ? Math.min(100, (g.inProgress / g.required) * 100) : 0}%` }} />
                </div>
              )}
              <p className="note">{g.note}</p>
              {g.courses.length > 0 && (
              <details>
                <summary>
                  <span className="chev k-flip inline-flex"><Glyph d={SCREEN_ICONS.chev} size={14} stroke={2.4} /></span>
                  <span>{t('dp.seeCourses')}</span>
                </summary>
                <ul className="g-cs">
                  {g.courses.map((c) => (
                    <li key={`${c.code}-${c.name}`}>
                      <span>
                        <bdi>{c.name}</bdi> <span dir="ltr" className="k-code">{c.code}</span>
                      </span>
                      <span style={{ fontWeight: 600, whiteSpace: 'nowrap', color: c.status === 'passed' ? '#18663F' : c.status === 'now' ? '#5A3B66' : '#5A657D' }}>
                        {c.status === 'passed' ? `${t('dp.passed')} ${c.grade ? ltr(c.grade) : ''}`.trim() : c.status === 'now' ? t('dp.now') : t('dp.notYet')}
                      </span>
                    </li>
                  ))}
                </ul>
              </details>
              )}
            </div>
          ))
        ) : req.error != null && !hasNoRecord(req.error) ? (
          <div className="k-pad"><ErrorBlock error={req.error} onRetry={req.reload} /></div>
        ) : (
          <div className="k-pad flex flex-col gap-3">
            <p className="k-small" style={{ margin: 0, color: '#353B49' }}>
              {t('progress.requirements')}:{' '}
              <strong>{t('common.of', { a: num(audit.satisfied_requirements_count, fmtNumber), b: num(audit.total_requirements_count, fmtNumber) })}</strong>
            </p>
            <p className="k-why">{t('dp.reqUnavailable')}</p>
          </div>
        )}
      </section>

      {training && (
        <section className="k-card k-pad flex flex-col gap-2.5" aria-labelledby="g-ft">
          <div className="flex flex-wrap items-baseline gap-2.5">
            <h2 className="k-sec" id="g-ft">{t('dp.ftT')}</h2>
            {weeksDone !== null && weeksTotal !== null && <span className="k-muted k-small">{t('dp.ftOf', { done: fmtNumber(weeksDone), total: fmtNumber(weeksTotal) })}</span>}
          </div>
          {weeksTotal !== null && weeksTotal > 0 && (
            <div className="g-weeks" role="img" aria-label={t('home.weeksLabel', { done: num(weeksDone, fmtNumber), total: fmtNumber(weeksTotal) })}>
              {Array.from({ length: Math.min(weeksTotal, 16) }, (_, i) => (
                <i key={i} style={i < (weeksDone ?? 0) ? { background: '#5A3B66', borderColor: '#5A3B66' } : { background: '#FFFFFF', borderColor: '#BBC3D5' }} />
              ))}
            </div>
          )}
          <p className="k-why" style={{ fontSize: 13.5, color: '#353B49' }}>{trainingCaption(t, fmtNumber, training, earned)}</p>
        </section>
      )}
    </Screen>
  );
}
