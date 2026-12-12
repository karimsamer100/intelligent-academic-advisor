import { Link } from 'react-router-dom';
import { PageShell, useStudentData } from '../../components/StudentLayout';
import { Alert, ErrorBlock, Icon, LoadingBlock, PageHeader } from '../../components/ui';
import { useI18n } from '../../i18n/I18nProvider';
import { num, programName, regulationYear } from '../../lib/format';

function CourseCodes({ codes }: { codes: string[] }) {
  const { t } = useI18n();
  if (!codes.length) return <p className="text-sm text-muted">{t('progress.noCourses')}</p>;
  return (
    <ul className="flex flex-wrap gap-1.5">
      {codes.map((c) => (
        <li key={c} className="code rounded-md border border-line bg-subtle px-2 py-0.5">
          {c}
        </li>
      ))}
    </ul>
  );
}

export function ProgressPage() {
  const { t, fmtNumber, locale } = useI18n();
  const { summary, summaryError, reloadSummary, extras } = useStudentData();

  if (summaryError) return <PageShell><ErrorBlock error={summaryError} onRetry={reloadSummary} /></PageShell>;
  if (!summary) return <PageShell><LoadingBlock /></PageShell>;

  const { credits, degree_audit: audit } = summary;
  const pct = credits.completed !== null && credits.required ? Math.min(100, (credits.completed / credits.required) * 100) : null;
  const auditUnavailable = audit.satisfied_requirements_count === null && audit.total_requirements_count === null;
  const training = extras?.field_training;

  return (
    <PageShell>
      <PageHeader
        title={t('progress.title')}
        subtitle={t('progress.subtitle', { program: programName(summary.program, locale), regulation: regulationYear(summary.regulation) })}
        actions={
          <Link to="/" state={{ fresh: Date.now(), ask: t('progress.askQuestion') }} className="inline-flex items-center gap-2 rounded-[10px] border border-line bg-surface px-4 py-2.5 font-medium hover:border-primary">
            {t('progress.ask')}
            <Icon name="arrow" size={16} className="rtl:-scale-x-100" />
          </Link>
        }
      />

      <div className="space-y-5">
        <section className="card p-5" aria-labelledby="cr-h">
          <h2 id="cr-h" className="font-semibold">{t('progress.credits')}</h2>
          <div className="mt-4 h-3 overflow-hidden rounded-full bg-subtle" role="img" aria-label={pct === null ? t('common.unavailable') : `${Math.round(pct)}%`}>
            {pct !== null && <div className="h-full rounded-full bg-primary" style={{ width: `${pct}%` }} />}
          </div>
          <dl className="mt-4 grid grid-cols-3 gap-3">
            {(['completed', 'required', 'remaining'] as const).map((k) => (
              <div key={k}>
                <dt className="text-sm text-muted">{t(`progress.${k}`)}</dt>
                <dd className="text-2xl font-semibold">{num(credits[k], fmtNumber)}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-3 text-[13px] text-muted">{t('progress.calcNote')}</p>
        </section>

        <section className="card p-5" aria-labelledby="au-h">
          <h2 id="au-h" className="font-semibold">{t('progress.audit')}</h2>
          {auditUnavailable && (
            <div className="mt-3">
              <Alert tone="review">{t('progress.unavailable')}</Alert>
            </div>
          )}
          <dl className="mt-4 grid gap-3 sm:grid-cols-3">
            <div>
              <dt className="text-sm text-muted">{t('progress.requirements')}</dt>
              <dd className="text-2xl font-semibold">
                {t('common.of', { a: num(audit.satisfied_requirements_count, fmtNumber), b: num(audit.total_requirements_count, fmtNumber) })}
              </dd>
            </div>
            <div>
              <dt className="text-sm text-muted">{t('progress.auditStatus')}</dt>
              <dd className="code mt-1 inline-block rounded-md bg-subtle px-2 py-0.5">{audit.status ?? '—'}</dd>
            </div>
            <div>
              <dt className="text-sm text-muted">{t('progress.setStatus')}</dt>
              <dd className="code mt-1 inline-block rounded-md bg-subtle px-2 py-0.5">{audit.requirement_set_status ?? '—'}</dd>
            </div>
          </dl>
        </section>

        {training && (
          <section className="card p-5" aria-labelledby="ft-h">
            <h2 id="ft-h" className="font-semibold">{t('progress.training')}</h2>
            <p className="mt-2">
              {training.status === 'LOCKED' && training.opens_at_credits !== null
                ? t('progress.trainingLocked', {
                    n: fmtNumber(training.opens_at_credits),
                    away: num(credits.completed === null ? null : Math.max(0, training.opens_at_credits - credits.completed), fmtNumber),
                  })
                : training.status === 'OPEN'
                  ? t('progress.trainingOpen')
                  : training.status === 'IN_PROGRESS'
                    ? t('progress.trainingProgress', { done: num(training.weeks_completed, fmtNumber), total: num(training.weeks_required, fmtNumber) })
                    : training.status === 'DONE'
                      ? t('progress.trainingDone')
                      : t('common.unavailable')}
            </p>
            <Link to="/" state={{ fresh: Date.now(), ask: t('progress.trainingQuestion') }} className="mt-3 inline-flex items-center gap-1 text-sm font-medium underline underline-offset-4">
              {t('progress.trainingAsk')}
              <Icon name="arrow" size={14} className="rtl:-scale-x-100" />
            </Link>
          </section>
        )}

        <div className="grid gap-5 md:grid-cols-2">
          <section className="card p-5" aria-labelledby="cur-h">
            <h2 id="cur-h" className="mb-3 font-semibold">{t('progress.current')}</h2>
            <CourseCodes codes={summary.current_courses} />
          </section>
          <section className="card p-5" aria-labelledby="pas-h">
            <h2 id="pas-h" className="mb-3 font-semibold">
              {t('progress.passed')} <span className="font-normal text-muted">· {t('progress.passedCount', { n: fmtNumber(summary.passed_courses_count) })}</span>
            </h2>
            <CourseCodes codes={summary.passed_courses} />
          </section>
        </div>

        <p dir="auto" className="text-[13px] text-muted text-start">{summary.notice}</p>
      </div>
    </PageShell>
  );
}
