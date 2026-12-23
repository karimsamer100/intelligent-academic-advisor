import { useMemo } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { isApiError } from '../../api';
import type { AdvisorStudentDetail, ReviewCase } from '../../api';
import { AdvisorShell, useAdvisorData } from '../../components/AdvisorLayout';
import { caseWhy, levelText, RecordAside, RiskBadge, TONE, useRisk } from '../../components/advisorParts';
import { EmptyCard, SCREEN_ICONS } from '../../components/screen';
import { Glyph, useIsDesktop } from '../../components/shell';
import { ErrorBlock } from '../../components/ui';
import { reviewReasonText, useAdvisorStudent, useAdvisorStudents } from '../../data';
import { usePageTitle } from '../../hooks/usePageTitle';
import { useI18n } from '../../i18n/I18nProvider';
import { caseLabel, levelLabel, ltr, num, regulationYear, waitingAge } from '../../lib/format';
import { useRemembered } from '../../lib/remembered';
import { matchesStudent } from '../../lib/studentSearch';

type Tab = 'waiting' | 'replied' | 'all';
type Sort = 'oldest' | 'newest' | 'name' | 'gpa';
const SORTS: Sort[] = ['oldest', 'newest', 'name', 'gpa'];
const isDone = (c: ReviewCase) => c.status === 'REVIEWED';
const isReplied = (c: ReviewCase) => c.advisor_reply !== null;
const isWaiting = (c: ReviewCase) => !isReplied(c) && !isDone(c);

function Heading({ title, sub }: { title: string; sub?: string }) {
  usePageTitle(title);
  return (
    <section className="k-h">
      <div>
        <h1 className="text-2xl lg:text-[30px]">{title}</h1>
        {sub && <p>{sub}</p>}
      </div>
    </section>
  );
}

function WhyChip({ c }: { c: ReviewCase }) {
  const { t } = useI18n();
  const tone = c.review_reasons.length ? TONE.review : TONE.neutral;
  return (
    <span className="k-chip" style={{ color: tone.fg, background: tone.bg, borderColor: tone.line, whiteSpace: 'normal', height: 'auto', minHeight: 26, padding: '4px 10px', maxWidth: '100%' }}>
      <span style={{ color: tone.icon, display: 'inline-flex', flex: 'none' }}><Glyph d={c.review_reasons.length ? SCREEN_ICONS.flag : SCREEN_ICONS.doc} size={14} stroke={2} /></span>
      <span dir="auto">{reviewReasonText(caseWhy(c, t(c.kind === 'QUESTION' ? 'av.direct' : 'av.sentByStudent')))}</span>
    </span>
  );
}

/** Queue: cases students sent, oldest first. Also the advisor home. */
export function AdvisorCasesPage() {
  const { t, locale, fmtNumber } = useI18n();
  const { cases, casesError, reloadCases } = useAdvisorData();
  const snapshots = useMemo(() => cases?.map((c) => c.student), [cases]);
  const risk = useRisk(snapshots);
  const desktop = useIsDesktop();
  const [params] = useSearchParams();
  const tab = (['waiting', 'replied', 'all'].includes(params.get('tab') ?? '') ? params.get('tab') : 'waiting') as Tab;
  const [query, setQuery] = useRemembered('queue.search', '');
  const [sort, setSort] = useRemembered<Sort>('queue.sort', 'oldest');
  const q = query.trim().toLowerCase();
  // Search matches the student's name or ID, or the question itself.
  const matched = useMemo(
    () =>
      (cases ?? []).filter(
        (c) => matchesStudent(c.student, q) || c.issue.toLowerCase().includes(q),
      ),
    [cases, q],
  );
  const sorted = useMemo(() => {
    const byDate = (a: ReviewCase, b: ReviewCase) => a.created_at.localeCompare(b.created_at);
    return [...matched].sort((a, b) => {
      if (sort === 'newest') return -byDate(a, b);
      if (sort === 'name') return a.student.display_name.localeCompare(b.student.display_name, locale) || byDate(a, b);
      // Lowest GPA first; students without a GPA go last.
      if (sort === 'gpa') return (a.student.gpa ?? Infinity) - (b.student.gpa ?? Infinity) || byDate(a, b);
      return byDate(a, b);
    });
  }, [matched, sort, locale]);
  const counts = { waiting: sorted.filter(isWaiting).length, replied: sorted.filter(isReplied).length, all: sorted.length };
  const shown = sorted.filter((c) => (tab === 'all' ? true : tab === 'waiting' ? isWaiting(c) : isReplied(c)));
  const meta = (c: ReviewCase) => t('aq.meta2', { level: c.student.level ? levelLabel(c.student.level, locale) : '—', reg: regulationYear(c.student.regulation) });

  return (
    <AdvisorShell wide>
      <Heading title={t('adv.queue')} sub={t('aq.sub')} />
      <nav className="k-tabs" aria-label={t('aq.filter')}>
        {(['waiting', 'replied', 'all'] as const).map((k) => (
          <Link key={k} to={{ search: k === 'waiting' ? '' : `?tab=${k}` }} replace className={k === tab ? 'on' : ''} aria-current={k === tab ? 'page' : undefined}>
            <span>{t(`aq.${k}`)}</span>
            <span className="k-cnt">{fmtNumber(counts[k])}</span>
          </Link>
        ))}
      </nav>
      <div className="flex flex-wrap items-center gap-3">
        <label className="k-field relative min-w-[240px] flex-1" style={{ flexDirection: 'row', alignItems: 'center', gap: 0 }}>
          <span className="sr-only">{t('aq.search')}</span>
          <input className="k-input w-full" type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t('aq.ph')} />
        </label>
        <label className="flex items-center gap-2">
          <span className="k-muted k-small">{t('aq.sort')}</span>
          <select className="k-input" style={{ minHeight: 40, width: 'auto' }} value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
            {SORTS.map((s) => (
              <option key={s} value={s}>{t(`aq.s.${s}` as 'aq.s.oldest')}</option>
            ))}
          </select>
        </label>
      </div>
      {casesError != null && <ErrorBlock error={casesError} onRetry={reloadCases} />}
      {!cases && !casesError && <div role="status" aria-label={t('common.loading')} className="k-card k-pad"><span className="k-sk aa-skel" style={{ width: '50%', height: 14 }} /></div>}
      {cases && shown.length === 0 && q && (
        <EmptyCard glyph={SCREEN_ICONS.doc} title={t('aq.noMatchT')} text={t('aq.noMatchP')} cta={t('aq.clear')} onClick={() => setQuery('')} />
      )}
      {cases && shown.length === 0 && !q && (
        <EmptyCard glyph={SCREEN_ICONS.check} title={t('aq.emptyT')} text={t('aq.emptyP')} cta={t('aq.emptyCta')} to="/advisor/students" />
      )}
      {cases && shown.length > 0 && desktop && (
        <section className="k-card" style={{ overflow: 'hidden' }}>
          <table className="k-tbl">
            <thead>
              <tr>
                <th>{t('aq.cStudent')}</th>
                <th>{t('aq.cQ')}</th>
                <th>{t('aq.cWhy')}</th>
                <th>{t('aq.cRisk')}</th>
                <th className="k-num">{t('aq.cWait')}</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((c) => (
                <tr key={c.case_id}>
                  <td>
                    <div className="q-st">
                      <strong>{c.student.display_name}</strong>
                      <small dir="ltr" style={{ textAlign: 'start', whiteSpace: 'nowrap' }}>{c.student.university_id}</small>
                      <small>{meta(c)}</small>
                    </div>
                  </td>
                  <td><Link className="q-q" to={`/advisor/cases/${c.case_id}`} dir="auto">{c.issue}</Link></td>
                  <td><WhyChip c={c} /></td>
                  <td><RiskBadge studentId={c.student.student_id} risks={risk.data} /></td>
                  <td className="k-num"><span style={{ fontWeight: isWaiting(c) ? 600 : 400 }}>{isWaiting(c) ? waitingAge(c.created_at, locale) : '—'}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      {cases && shown.length > 0 && !desktop && (
        <section className="k-card" style={{ overflow: 'hidden' }}>
          {shown.map((c) => (
            <Link key={c.case_id} to={`/advisor/cases/${c.case_id}`} className="c-item">
              <strong dir="auto" className="text-start">{c.issue}</strong>
              <span className="k-muted k-small">{c.student.display_name} · <span dir="ltr">{c.student.university_id}</span></span>
              <span className="m"><WhyChip c={c} /></span>
              <span className="m">
                <RiskBadge studentId={c.student.student_id} risks={risk.data} />
                <span>{isWaiting(c) ? waitingAge(c.created_at, locale) : '—'}</span>
              </span>
            </Link>
          ))}
        </section>
      )}
    </AdvisorShell>
  );
}

type Filter = 'all' | 'risk' | 'case';

export function AdvisorStudentsPage() {
  const { t, locale, fmtNumber } = useI18n();
  const students = useAdvisorStudents();
  const risk = useRisk(students.data);
  const desktop = useIsDesktop();
  const [query, setQuery] = useRemembered('students.search', '');
  const [filter, setFilter] = useRemembered<Filter>('students.filter', 'all');
  const hasRisk = !!risk.data;
  const rank = (id: string) => ({ high: 0, medium: 1, low: 2 })[risk.data?.[id]?.level ?? 'low'];

  const base = useMemo(() => {
    return (students.data ?? [])
      .filter((s) => matchesStudent(s, query))
      .sort((a, b) => (hasRisk ? rank(a.student_id) - rank(b.student_id) : 0) || a.display_name.localeCompare(b.display_name, locale));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [students.data, query, risk.data, locale]);
  const atRisk = (id: string) => risk.data?.[id]?.level === 'high' || risk.data?.[id]?.level === 'medium';
  const shown = base.filter((s) => (filter === 'risk' ? atRisk(s.student_id) : filter === 'case' ? s.open_cases > 0 : true));
  const filters: Array<{ k: Filter; n: number }> = [
    { k: 'all', n: base.length },
    ...(hasRisk ? [{ k: 'risk' as const, n: base.filter((s) => atRisk(s.student_id)).length }] : []),
    { k: 'case', n: base.filter((s) => s.open_cases > 0).length },
  ];
  const total = students.data?.length ?? 0;

  return (
    <AdvisorShell wide>
      <Heading title={t('adv.students')} sub={students.data ? t(hasRisk ? 'as.sub' : 'as.subPlain', { n: fmtNumber(total) }) : undefined} />
      <div className="flex flex-wrap items-center gap-3">
        <label className="k-field relative min-w-[240px] flex-1" style={{ flexDirection: 'row', alignItems: 'center', gap: 0 }}>
          <span className="sr-only">{t('as.search')}</span>
          <input className="k-input w-full" type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t('as.ph')} />
        </label>
        <div role="group" aria-label={t('as.filter')} className="flex flex-wrap gap-2">
          {filters.map((f) => (
            <button key={f.k} type="button" className="k-btn2" aria-pressed={filter === f.k} onClick={() => setFilter(f.k)} style={{ minHeight: 40, ...(filter === f.k ? { background: '#F5EFF4', borderColor: '#5A3B66' } : {}) }}>
              <span>{t(f.k === 'all' ? 'as.fAll' : f.k === 'risk' ? 'as.fRisk' : 'as.fCase')}</span>
              <span className="k-cnt">{fmtNumber(f.n)}</span>
            </button>
          ))}
        </div>
      </div>
      {students.error != null && <ErrorBlock error={students.error} onRetry={students.reload} />}
      {students.loading && <div role="status" aria-label={t('common.loading')} className="k-card k-pad"><span className="k-sk aa-skel" style={{ width: '50%', height: 14 }} /></div>}
      {students.data && shown.length === 0 && <EmptyCard glyph={SCREEN_ICONS.person} title={t('adv.noStudents')} text="" cta={t('as.fAll')} onClick={() => { setQuery(''); setFilter('all'); }} />}
      {students.data && shown.length > 0 && desktop && (
        <section className="k-card" style={{ overflow: 'hidden' }}>
          <table className="k-tbl">
            <thead>
              <tr>
                <th>{t('aq.cStudent')}</th><th>{t('as.cLevel')}</th><th className="k-num">{t('as.cGpa')}</th><th className="k-num">{t('as.cHrs')}</th><th>{t('as.cRisk')}</th><th className="k-num">{t('as.cCases')}</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((s) => (
                <tr key={s.student_id}>
                  <td>
                    <Link to={`/advisor/students/${s.student_id}`} className="q-st" style={{ textDecoration: 'none', color: 'inherit' }}>
                      <strong>{s.display_name}</strong>
                      <small dir="ltr" style={{ textAlign: 'start' }}>{s.university_id}</small>
                    </Link>
                  </td>
                  <td>
                    <span>{levelText(s.level, locale, t)}</span>
                    <span className="k-muted k-small" style={{ display: 'block' }}>{t('nav.regShort', { reg: regulationYear(s.regulation) })}</span>
                  </td>
                  <td className="k-num">
                    <strong style={{ fontWeight: 600 }}>{num(s.gpa, (v) => fmtNumber(v, 2))}</strong>
                    {s.gpa === null && <span className="k-muted k-small" style={{ display: 'block' }}>{t('as.noGrades')}</span>}
                  </td>
                  <td className="k-num">{num(s.credits_completed, fmtNumber)}</td>
                  <td><RiskBadge studentId={s.student_id} risks={risk.data} showWhy /></td>
                  <td className="k-num">{s.open_cases > 0 ? <Link className="k-link" to="/advisor">{fmtNumber(s.open_cases)}</Link> : <span className="k-muted">{fmtNumber(0)}</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}
      {students.data && shown.length > 0 && !desktop && (
        <section className="k-card" style={{ overflow: 'hidden' }}>
          {shown.map((s) => (
            <Link key={s.student_id} to={`/advisor/students/${s.student_id}`} className="c-item">
              <strong>{s.display_name}</strong>
              <span className="k-muted k-small"><span dir="ltr">{s.university_id}</span> · {levelText(s.level, locale, t)} · {t('as.cGpa')} {num(s.gpa, (v) => fmtNumber(v, 2))}</span>
              <span className="m">
                <RiskBadge studentId={s.student_id} risks={risk.data} />
                {s.open_cases > 0 && <span>{t('as.cCases')}: {fmtNumber(s.open_cases)}</span>}
              </span>
            </Link>
          ))}
        </section>
      )}
    </AdvisorShell>
  );
}

/** Courses and grades from the student's imported record, newest term first. */
function StudentCourses({ detail }: { detail: AdvisorStudentDetail }) {
  const { t, locale, fmtDate, fmtNumber } = useI18n();
  const c = detail.courses;
  return (
    <section className="flex flex-col gap-3" aria-labelledby="st-c">
      <div>
        <h2 id="st-c" className="m-0 text-xl font-semibold">{t('av.coursesT')}</h2>
        <p className="k-muted k-small m-0">
          {c ? t('av.coursesDate', { date: fmtDate(c.record_date) }) : t('av.coursesNone', { name: detail.student.first_name })}
          {c && c.history_coverage !== 'COMPLETE' && ` ${t('av.partial')}`}
        </p>
      </div>
      {c && c.current.length > 0 && (
        <div className="k-card k-pad flex flex-col gap-2">
          <p className="k-lab">{t('av.nowT')}</p>
          <div className="flex flex-wrap gap-2">
            {c.current.map((x) => <span key={x.code} className="k-src"><strong dir="ltr">{x.code}</strong> <span dir="auto">{x.name}</span></span>)}
          </div>
        </div>
      )}
      {c?.terms.filter((term) => term.courses.length > 0).map((term) => (
        <div key={term.term_id} className="k-card" style={{ overflow: 'hidden' }}>
          <table className="k-tbl ev-term">
            <caption>
              <strong>{locale === 'ar' ? term.label_ar : term.label_en}</strong>{' '}
              {term.term_gpa !== null && <span className="k-muted k-small">{t('av.termGpa', { gpa: fmtNumber(term.term_gpa, 2) })}</span>}
            </caption>
            <thead className="sr-only"><tr><th>{t('av.course')}</th><th>{t('av.grade')}</th></tr></thead>
            <tbody>
              {term.courses.map((x) => (
                <tr key={x.code}>
                  <td>
                    <strong dir="ltr">{x.code}</strong> <span dir="auto">{(locale === 'ar' && x.name_ar) || x.name_en}</span>
                    {!!x.attempts?.length && <span className="k-muted k-small" style={{ display: 'block' }}>{t('av.earlier', { list: x.attempts.map((a) => `${a.grade ? ltr(a.grade) : t(`history.${a.status}`)} (${a.term})`).join(', ') })}</span>}
                  </td>
                  <td className="k-num" dir="ltr">{x.grade ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </section>
  );
}

/** One student: their record next to the cases they sent. */
export function AdvisorStudentPage() {
  const { t, fmtDate } = useI18n();
  const { studentId = '' } = useParams();
  const data = useAdvisorStudent(studentId);
  const s = data.data?.student;
  const notFound = isApiError(data.error) && data.error.status === 404;
  usePageTitle(s?.display_name ?? t('adv.students'));

  return (
    <AdvisorShell wide>
      <nav className="v-crumb" aria-label={t('av.crumb')}>
        <Link to="/advisor/students">{t('adv.students')}</Link>
        <span className="k-flip inline-flex"><Glyph d={SCREEN_ICONS.chev} size={14} stroke={2} /></span>
        <span aria-current="page">{s?.display_name ?? '…'}</span>
      </nav>
      {data.loading && <div role="status" aria-label={t('common.loading')} className="k-card k-pad"><span className="k-sk aa-skel" style={{ width: '50%', height: 14 }} /></div>}
      {notFound && <EmptyCard glyph={SCREEN_ICONS.person} title={t('av.noStudentT')} text={t('av.noStudentP')} cta={t('adv.students')} to="/advisor/students" />}
      {data.error != null && !notFound && <ErrorBlock error={data.error} onRetry={data.reload} />}
      {s && data.data && (
        <div className="v-grid">
          <RecordAside student={s} />
          <div className="flex flex-col gap-3.5">
            <h1 className="m-0 text-2xl font-semibold">{t('av.studentCases', { name: s.first_name })}</h1>
            {data.data.cases.length === 0 && <p className="k-muted">{t('adv.noStudentCases', { name: s.first_name })}</p>}
            {data.data.cases.length > 0 && (
              <section className="k-card" style={{ overflow: 'hidden' }}>
                {data.data.cases.map((c) => (
                  <Link key={c.case_id} to={`/advisor/cases/${c.case_id}`} className="c-item">
                    <strong dir="auto" className="text-start">{c.issue}</strong>
                    <span className="m">
                      <span dir="ltr">{caseLabel(c.case_id)}</span>
                      <span>{fmtDate(c.created_at)}</span>
                      <span>{t(isDone(c) ? 'av.sDone' : isReplied(c) ? 'av.sReplied' : 'aq.waiting')}</span>
                    </span>
                  </Link>
                ))}
              </section>
            )}
            <StudentCourses detail={data.data} />
            <p className="k-guide">{t('adv.studentPrivacy', { name: s.first_name })}</p>
          </div>
        </div>
      )}
    </AdvisorShell>
  );
}
