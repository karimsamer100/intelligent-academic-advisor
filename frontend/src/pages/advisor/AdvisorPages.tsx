import { useMemo, useState, type ReactNode } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ext, type AdvisorStudentItem, type ReviewCase } from '../../api';
import { useAuth } from '../../auth/AuthProvider';
import { AdvisorShell, useAdvisorData } from '../../components/AdvisorLayout';
import { StandingLabel } from '../../components/cases';
import { CaseStatusChip, EmptyState, ErrorBlock, Icon, LoadingBlock, PageHeader } from '../../components/ui';
import { useAsync } from '../../hooks/useAsync';
import { useI18n } from '../../i18n/I18nProvider';
import { num, regulationYear } from '../../lib/format';

// TODO(backend): every advisor screen runs on mock data (cases, assigned students).

function reasonOf(c: ReviewCase, fallback: string) {
  return c.review_reasons[0] ?? fallback;
}

export function CasesTable({ cases }: { cases: ReviewCase[] }) {
  const { t, fmtDate } = useI18n();
  return (
    <div className="card overflow-x-auto">
      <table className="w-full min-w-[720px] text-sm">
        <thead>
          <tr className="text-muted">
            <th scope="col" className="px-5 py-3 text-start font-medium">{t('adv.col.case')}</th>
            <th scope="col" className="px-3 py-3 text-start font-medium">{t('adv.col.student')}</th>
            <th scope="col" className="px-3 py-3 text-start font-medium">{t('adv.col.reason')}</th>
            <th scope="col" className="px-3 py-3 text-start font-medium">{t('adv.col.status')}</th>
            <th scope="col" className="px-5 py-3 text-end font-medium">{t('adv.col.sent')}</th>
          </tr>
        </thead>
        <tbody>
          {cases.map((c) => (
            <tr key={c.case_id} className="border-t border-line align-top">
              <td className="max-w-[280px] px-5 py-3.5">
                <Link to={`/advisor/cases/${c.case_id}`} dir="auto" className="line-clamp-2 text-start font-semibold hover:underline">
                  {c.issue}
                </Link>
                <span className="code text-muted">{c.case_id}</span>
              </td>
              <td className="px-3 py-3.5">
                <span className="block font-medium">{c.student.display_name}</span>
                <span className="code text-muted">{c.student.university_id}</span>
              </td>
              <td dir="auto" className="max-w-[260px] px-3 py-3.5 text-start text-muted">
                {reasonOf(c, t('case.reasonDefault'))}
              </td>
              <td className="px-3 py-3.5">
                <CaseStatusChip status={c.status} audience="advisor" />
              </td>
              <td className="whitespace-nowrap px-5 py-3.5 text-end text-muted">{fmtDate(c.created_at, true)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function StudentsTable({ students }: { students: AdvisorStudentItem[] }) {
  const { t, fmtNumber } = useI18n();
  return (
    <div className="card overflow-x-auto">
      <table className="w-full min-w-[720px] text-sm">
        <thead>
          <tr className="text-muted">
            <th scope="col" className="px-5 py-3 text-start font-medium">{t('adv.col.student')}</th>
            <th scope="col" className="px-3 py-3 text-start font-medium">{t('adv.col.regulation')}</th>
            <th scope="col" className="px-3 py-3 text-start font-medium">{t('adv.col.gpa')}</th>
            <th scope="col" className="px-3 py-3 text-start font-medium">{t('adv.col.credits')}</th>
            <th scope="col" className="px-3 py-3 text-start font-medium">{t('adv.col.standing')}</th>
            <th scope="col" className="px-5 py-3 text-end font-medium">{t('adv.col.openCases')}</th>
          </tr>
        </thead>
        <tbody>
          {students.map((s) => (
            <tr key={s.student_id} className="border-t border-line">
              <td className="px-5 py-3.5">
                <Link to={`/advisor/students/${s.student_id}`} className="block font-semibold hover:underline">
                  {s.display_name}
                </Link>
                <span className="code text-muted">{s.university_id}</span>
              </td>
              <td className="px-3 py-3.5">{regulationYear(s.regulation)}</td>
              <td className={`px-3 py-3.5 font-medium ${s.academic_standing === 'WARNING' ? 'text-danger' : ''}`}>{num(s.gpa, (v) => fmtNumber(v, 2))}</td>
              <td className="px-3 py-3.5">{t('home.creditsValue', { done: num(s.credits_completed, fmtNumber), total: num(s.credits_required, fmtNumber) })}</td>
              <td className="px-3 py-3.5"><StandingLabel standing={s.academic_standing} /></td>
              <td className="px-5 py-3.5 text-end font-medium">{s.open_cases || '—'}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function AdvisorHomePage() {
  const { t, fmtNumber } = useI18n();
  const { account } = useAuth();
  const { cases, casesError, reloadCases } = useAdvisorData();
  const students = useAsync(() => ext.listAdvisorStudents());
  const open = (cases ?? []).filter((c) => c.status !== 'REVIEWED');
  const warning = (students.data ?? []).filter((s) => s.academic_standing === 'WARNING');
  const kpis = [
    { key: 'adv.kpi.new', value: cases ? cases.filter((c) => c.status === 'SENT').length : null },
    { key: 'adv.kpi.review', value: cases ? cases.filter((c) => c.status === 'IN_REVIEW').length : null },
    { key: 'adv.kpi.warning', value: students.data ? warning.length : null },
    { key: 'adv.kpi.students', value: students.data ? students.data.length : null },
  ] as const;

  return (
    <AdvisorShell>
      <PageHeader title={t('adv.greeting', { name: account?.display_name ?? '' })} />
      <dl className="mb-8 grid grid-cols-2 gap-3 lg:grid-cols-4">
        {kpis.map((k) => (
          <div key={k.key} className="card p-4">
            <dt className="text-sm text-muted">{t(k.key)}</dt>
            <dd className="mt-1 text-3xl font-semibold">{num(k.value, fmtNumber)}</dd>
          </div>
        ))}
      </dl>

      <section aria-labelledby="wait-h" className="mb-8">
        <div className="mb-3 flex items-center justify-between">
          <h2 id="wait-h" className="text-lg font-semibold">{t('adv.waiting')}</h2>
          <Link to="/advisor/cases" className="inline-flex items-center gap-1 text-sm font-medium underline underline-offset-4">
            {t('adv.allCases')}
            <Icon name="arrow" size={14} className="rtl:-scale-x-100" />
          </Link>
        </div>
        {casesError != null && <ErrorBlock error={casesError} onRetry={reloadCases} />}
        {!cases && !casesError && <LoadingBlock />}
        {cases && (open.length ? <CasesTable cases={open} /> : <EmptyState title={t('adv.noCases')} />)}
      </section>

      <section aria-labelledby="warn-h">
        <h2 id="warn-h" className="mb-3 text-lg font-semibold">{t('adv.underWarning')}</h2>
        {students.loading && <LoadingBlock />}
        {students.error != null && <ErrorBlock error={students.error} onRetry={students.reload} />}
        <ul className="grid gap-3 md:grid-cols-3">
          {warning.map((s) => (
            <li key={s.student_id}>
              <Link to={`/advisor/students/${s.student_id}`} className="card block p-4 hover:border-primary">
                <span className="block font-semibold">{s.display_name}</span>
                <span className="code text-[13px] text-muted">{s.university_id}</span>
                <span className="mt-3 flex items-center justify-between text-sm">
                  <StandingLabel standing={s.academic_standing} />
                  <span className="font-semibold text-danger">{num(s.gpa, (v) => fmtNumber(v, 2))}</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </AdvisorShell>
  );
}

export function AdvisorCasesPage() {
  const { t } = useI18n();
  const { cases, casesError, reloadCases } = useAdvisorData();
  const [filter, setFilter] = useState<'open' | 'reviewed' | 'all'>('open');
  const counts = {
    open: cases?.filter((c) => c.status !== 'REVIEWED').length ?? 0,
    reviewed: cases?.filter((c) => c.status === 'REVIEWED').length ?? 0,
    all: cases?.length ?? 0,
  };
  const shown = (cases ?? []).filter((c) => (filter === 'all' ? true : filter === 'open' ? c.status !== 'REVIEWED' : c.status === 'REVIEWED'));

  return (
    <AdvisorShell>
      <PageHeader
        title={t('adv.casesTitle')}
        subtitle={t('adv.casesSub')}
        actions={
          <div role="group" aria-label={t('adv.casesTitle')} className="inline-flex rounded-[10px] border border-line bg-canvas p-1">
            {(['open', 'reviewed', 'all'] as const).map((f) => (
              <button
                key={f}
                type="button"
                aria-pressed={filter === f}
                onClick={() => setFilter(f)}
                className={`rounded-md px-3 py-1.5 text-sm ${filter === f ? 'bg-surface font-semibold shadow-sm' : 'text-muted hover:text-ink'}`}
              >
                {t(`adv.filter.${f}`)} <span className="text-muted">{counts[f]}</span>
              </button>
            ))}
          </div>
        }
      />
      {casesError != null && <ErrorBlock error={casesError} onRetry={reloadCases} />}
      {!cases && !casesError && <LoadingBlock />}
      {cases && (shown.length ? <CasesTable cases={shown} /> : <EmptyState title={t('adv.noCases')} />)}
    </AdvisorShell>
  );
}

export function AdvisorStudentsPage() {
  const { t } = useI18n();
  const students = useAsync(() => ext.listAdvisorStudents());
  const [query, setQuery] = useState('');
  const [onlyWarning, setOnlyWarning] = useState(false);
  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (students.data ?? []).filter(
      (s) =>
        (!onlyWarning || s.academic_standing === 'WARNING') &&
        (!q || s.display_name.toLowerCase().includes(q) || s.university_id.includes(q)),
    );
  }, [students.data, query, onlyWarning]);

  return (
    <AdvisorShell>
      <PageHeader title={t('adv.studentsTitle')} subtitle={students.data && t('adv.studentsSub', { n: students.data.length })} />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <label className="relative min-w-[240px] flex-1 sm:max-w-sm">
          <span className="sr-only">{t('adv.search')}</span>
          <Icon name="search" size={16} className="pointer-events-none absolute start-3 top-1/2 -translate-y-1/2 text-muted" />
          <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t('adv.search')} className="field ps-9" />
        </label>
        <button
          type="button"
          aria-pressed={onlyWarning}
          onClick={() => setOnlyWarning((v) => !v)}
          className={`inline-flex items-center gap-2 rounded-[10px] border px-3 py-2.5 text-sm font-medium ${onlyWarning ? 'border-danger bg-danger-soft text-danger' : 'border-line bg-surface'}`}
        >
          <Icon name="alert" size={16} />
          {t('adv.onlyWarning')}
        </button>
      </div>
      {students.loading && <LoadingBlock />}
      {students.error != null && <ErrorBlock error={students.error} onRetry={students.reload} />}
      {students.data && (shown.length ? <StudentsTable students={shown} /> : <EmptyState icon="users" title={t('adv.noStudents')} />)}
    </AdvisorShell>
  );
}

export function AdvisorStudentPage() {
  const { t, fmtNumber, fmtDate } = useI18n();
  const { studentId = '' } = useParams();
  const data = useAsync(() => ext.getAdvisorStudent(studentId), [studentId]);
  const s = data.data?.student;

  return (
    <AdvisorShell>
      <nav aria-label="Breadcrumb" className="mb-4 text-sm text-muted">
        <Link to="/advisor/students" className="hover:underline">{t('adv.breadcrumbStudents')}</Link>
        <span className="mx-2">/</span>
        <span className="text-ink">{s?.display_name ?? '…'}</span>
      </nav>
      {data.loading && <LoadingBlock />}
      {data.error != null && <ErrorBlock error={data.error} onRetry={data.reload} />}
      {s && data.data && (
        <>
          <PageHeader title={s.display_name} subtitle={<span className="code">{s.university_id}</span>} />
          <div className="grid gap-5 lg:grid-cols-[1fr_320px]">
            <section aria-labelledby="sc-h">
              <h2 id="sc-h" className="mb-3 text-lg font-semibold">{t('adv.casesFrom', { name: s.first_name })}</h2>
              {data.data.cases.length === 0 && <EmptyState title={t('adv.noStudentCases', { name: s.first_name })} />}
              <ul className="space-y-3">
                {data.data.cases.map((c) => (
                  <li key={c.case_id}>
                    <Link to={`/advisor/cases/${c.case_id}`} className="card block p-4 hover:border-primary">
                      <span className="flex flex-wrap items-start justify-between gap-2">
                        <span dir="auto" className="min-w-0 flex-1 text-start font-semibold">{c.issue}</span>
                        <CaseStatusChip status={c.status} audience="advisor" />
                      </span>
                      <span className="mt-1 block text-[13px] text-muted">
                        <span className="code">{c.case_id}</span> · {fmtDate(c.created_at, true)}
                      </span>
                    </Link>
                  </li>
                ))}
              </ul>
              <p className="mt-5 flex gap-2 rounded-xl border border-line bg-subtle p-3.5 text-sm text-muted">
                <Icon name="lock" size={16} className="mt-0.5" />
                {t('adv.studentPrivacy', { name: s.first_name })}
              </p>
            </section>
            <SnapshotCard student={s} fmtNumber={fmtNumber} />
          </div>
        </>
      )}
    </AdvisorShell>
  );
}

export function SnapshotCard({
  student: s,
  fmtNumber,
  footer,
}: {
  student: ReviewCase['student'];
  fmtNumber: (v: number, d?: number) => string;
  footer?: ReactNode;
}) {
  const { t } = useI18n();
  const pct = s.credits_completed !== null && s.credits_required ? (s.credits_completed / s.credits_required) * 100 : null;
  const inProgressPct = s.credits_in_progress !== null && s.credits_required ? (s.credits_in_progress / s.credits_required) * 100 : 0;
  return (
    <section className="card h-fit p-5" aria-labelledby="snap-h">
      <h2 id="snap-h" className="mb-4 font-semibold">{t('adv.snapshot')}</h2>
      <dl className="grid grid-cols-2 gap-3 text-sm">
        <div>
          <dt className="text-muted">{t('case.regulation')}</dt>
          <dd className="font-medium">{regulationYear(s.regulation)}</dd>
        </div>
        <div>
          <dt className="text-muted">{t('case.level')}</dt>
          <dd className="font-medium">{s.level ?? '—'}</dd>
        </div>
        <div>
          <dt className="text-muted">{t('case.gpa')}</dt>
          <dd className={`text-lg font-semibold ${s.academic_standing === 'WARNING' ? 'text-danger' : ''}`}>{num(s.gpa, (v) => fmtNumber(v, 2))}</dd>
        </div>
        <div>
          <dt className="text-muted">{t('case.standing')}</dt>
          <dd className="font-medium"><StandingLabel standing={s.academic_standing} /></dd>
        </div>
      </dl>
      <div className="mt-4">
        <p className="text-sm text-muted">{t('case.credits')}</p>
        <p className="font-medium">
          {t('case.creditsValue', {
            done: num(s.credits_completed, fmtNumber),
            total: num(s.credits_required, fmtNumber),
            inProgress: num(s.credits_in_progress, fmtNumber),
          })}
        </p>
        <div className="mt-2 flex h-2 overflow-hidden rounded-full bg-subtle" aria-hidden>
          {pct !== null && <div className="h-full bg-primary" style={{ width: `${pct}%` }} />}
          {pct !== null && <div className="h-full bg-primary/30" style={{ width: `${inProgressPct}%` }} />}
        </div>
      </div>
      {footer}
    </section>
  );
}
