import { Link } from 'react-router-dom';
import { ext } from '../../api';
import { StandingLabel } from '../../components/cases';
import { PageShell, useStudentData } from '../../components/StudentLayout';
import { CaseStatusChip, ErrorBlock, Icon, LanguageToggle, LoadingBlock, PageHeader, ReviewStepper } from '../../components/ui';
import { useAsync } from '../../hooks/useAsync';
import { useI18n } from '../../i18n/I18nProvider';
import { num, programName, regulationYear } from '../../lib/format';

export function ProfilePage() {
  const { t, fmtNumber, fmtDate, locale } = useI18n();
  const { summary, summaryError, reloadSummary, extras } = useStudentData();
  // TODO(backend): review cases.
  const cases = useAsync(() => ext.listMyReviewCases());

  return (
    <PageShell>
      <PageHeader title={extras?.display_name ?? t('profile.title')} subtitle={t('app.program')} />

      <div className="space-y-5">
        <section className="card p-5" aria-labelledby="rec-h">
          <h2 id="rec-h" className="mb-4 font-semibold">{t('profile.record')}</h2>
          {summaryError != null && <ErrorBlock error={summaryError} onRetry={reloadSummary} />}
          {!summary && !summaryError && <LoadingBlock />}
          {summary && (
            <>
              <dl className="grid grid-cols-2 gap-4 text-sm sm:grid-cols-3">
                <div>
                  <dt className="text-muted">{t('profile.studentId')}</dt>
                  <dd className="code mt-0.5 font-medium">{extras?.university_id ?? '—'}</dd>
                </div>
                <div>
                  <dt className="text-muted">{t('profile.program')}</dt>
                  <dd className="mt-0.5 font-medium">{programName(summary.program, locale)}</dd>
                </div>
                <div>
                  <dt className="text-muted">{t('home.regulation')}</dt>
                  <dd className="mt-0.5 font-medium">{regulationYear(summary.regulation)}</dd>
                </div>
                <div>
                  <dt className="text-muted">{t('case.level')}</dt>
                  <dd className="mt-0.5 font-medium">{extras?.level ?? '—'}</dd>
                </div>
                <div>
                  <dt className="text-muted">{t('home.gpa')}</dt>
                  <dd className="mt-0.5 font-medium">{num(extras?.gpa, (v) => fmtNumber(v, 2))}</dd>
                </div>
                <div>
                  <dt className="text-muted">{t('home.standing')}</dt>
                  <dd className="mt-0.5 font-medium"><StandingLabel standing={extras?.academic_standing ?? null} /></dd>
                </div>
                <div>
                  <dt className="text-muted">{t('home.credits')}</dt>
                  <dd className="mt-0.5 font-medium">
                    {t('home.creditsValue', { done: num(summary.credits.completed, fmtNumber), total: num(summary.credits.required, fmtNumber) })}
                  </dd>
                </div>
              </dl>
              <p dir="auto" className="mt-4 border-t border-line pt-3 text-[12px] text-muted text-start">{summary.notice}</p>
              <Link to="/import" className="mt-3 inline-flex items-center gap-1 text-sm font-medium underline underline-offset-4">
                {t('profile.reimport')}
              </Link>
            </>
          )}
        </section>

        <section className="card p-5" aria-labelledby="rev-h">
          <h2 id="rev-h" className="mb-4 font-semibold">{t('profile.reviews')}</h2>
          {cases.loading && <LoadingBlock />}
          {cases.error != null && <ErrorBlock error={cases.error} onRetry={cases.reload} />}
          {cases.data && cases.data.length === 0 && <p className="text-muted">{t('profile.reviewsEmpty')}</p>}
          <ul className="space-y-3">
            {cases.data?.map((c) => (
              <li key={c.case_id} className="rounded-xl border border-line p-4">
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <p dir="auto" className="min-w-0 flex-1 text-start font-medium">
                    {c.issue}
                  </p>
                  <CaseStatusChip status={c.status} />
                </div>
                <p className="mt-1 text-[13px] text-muted">
                  <span className="code">{c.case_id}</span> · {t('profile.sentOn', { date: fmtDate(c.created_at, true) })}
                  {c.opened_at && ` · ${t('profile.openedOn', { date: fmtDate(c.opened_at) })}`}
                  {c.reviewed_at && ` · ${t('profile.reviewedOn', { date: fmtDate(c.reviewed_at) })}`}
                </p>
                <div className="mt-3">
                  <ReviewStepper status={c.status} />
                </div>
                {c.advisor_reply && (
                  <div className="mt-3 border-s-4 border-ok ps-3">
                    <p className="text-sm font-semibold">{t('case.replyFrom', { name: c.advisor_reply.advisor_name })}</p>
                    <p dir="auto" className="whitespace-pre-wrap text-start text-sm">
                      {c.advisor_reply.text}
                    </p>
                  </div>
                )}
              </li>
            ))}
          </ul>
        </section>

        <section className="card p-5" aria-labelledby="lang-h">
          <h2 id="lang-h" className="mb-3 font-semibold">{t('profile.language')}</h2>
          <LanguageToggle />
        </section>

        <section className="card p-5" aria-labelledby="priv-h">
          <h2 id="priv-h" className="mb-2 flex items-center gap-2 font-semibold">
            <Icon name="lock" size={17} />
            {t('profile.privacy')}
          </h2>
          <p className="text-muted">{t('profile.privacyBody')}</p>
        </section>
      </div>
    </PageShell>
  );
}
