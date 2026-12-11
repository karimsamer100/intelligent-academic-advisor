import { Link } from 'react-router-dom';
import { ext, type CourseAttemptStatus } from '../../api';
import { PageShell } from '../../components/StudentLayout';
import { Chip, EmptyState, ErrorBlock, LoadingBlock, PageHeader } from '../../components/ui';
import { useAsync } from '../../hooks/useAsync';
import { useI18n } from '../../i18n/I18nProvider';
import type { Tone } from '../../lib/answer';
import { num } from '../../lib/format';

const STATUS_TONE: Record<CourseAttemptStatus, Tone> = {
  PASSED: 'ok',
  FAILED: 'danger',
  IN_PROGRESS: 'neutral',
  WITHDRAWN: 'review',
};

export function HistoryPage() {
  const { t, locale, fmtNumber } = useI18n();
  // TODO(backend): course history with grades.
  const history = useAsync(() => ext.getCourseHistory());

  return (
    <PageShell>
      <PageHeader title={t('history.title')} subtitle={t('history.subtitle')} />
      {history.loading && <LoadingBlock />}
      {history.error != null && <ErrorBlock error={history.error} onRetry={history.reload} />}
      {history.data && history.data.length === 0 && (
        <EmptyState
          icon="book"
          title={t('history.empty')}
          action={
            <Link to="/import" className="inline-flex rounded-[10px] bg-primary px-4 py-2.5 font-medium text-white hover:bg-primary-hover">
              {t('history.import')}
            </Link>
          }
        >
          {t('history.emptyBody')}
        </EmptyState>
      )}
      <div className="space-y-5">
        {history.data?.map((term) => (
          <section key={term.term_id} className="card overflow-hidden" aria-labelledby={`t-${term.term_id}`}>
            <header className="flex items-center justify-between border-b border-line bg-subtle px-5 py-3">
              <h2 id={`t-${term.term_id}`} className="font-semibold">
                {locale === 'ar' ? term.label_ar : term.label_en}
              </h2>
              <span className="text-sm text-muted">
                {t('history.termGpa')}: <span className="font-semibold text-ink">{num(term.term_gpa, (v) => fmtNumber(v, 2))}</span>
              </span>
            </header>
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-start text-muted">
                    <th scope="col" className="px-5 py-2.5 text-start font-medium">{t('history.course')}</th>
                    <th scope="col" className="px-3 py-2.5 text-start font-medium">{t('history.credits')}</th>
                    <th scope="col" className="px-3 py-2.5 text-start font-medium">{t('history.grade')}</th>
                    <th scope="col" className="px-5 py-2.5 text-start font-medium">{t('history.status')}</th>
                  </tr>
                </thead>
                <tbody>
                  {term.courses.map((c) => (
                    <tr key={c.code} className="border-t border-line">
                      <td className="px-5 py-3">
                        <span className="code font-medium">{c.code}</span>
                        <span className="ms-2">{locale === 'ar' ? c.name_ar : c.name_en}</span>
                      </td>
                      <td className="px-3 py-3">{fmtNumber(c.credits)}</td>
                      <td className="px-3 py-3 font-semibold">
                        <span className="code">{c.grade ?? '—'}</span>
                      </td>
                      <td className="px-5 py-3">
                        <Chip tone={STATUS_TONE[c.status]} icon={c.status === 'IN_PROGRESS' ? 'dot' : undefined}>
                          {t(`history.${c.status}`)}
                        </Chip>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        ))}
      </div>
    </PageShell>
  );
}
