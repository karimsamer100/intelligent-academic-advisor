import { useEffect, useId, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { ext, isApiError, type AdvisorCaseDetail } from '../../api';
import { AdvisorShell, useAdvisorData } from '../../components/AdvisorLayout';
import { CaseSummaryCard } from '../../components/cases';
import { Alert, Button, CaseStatusChip, EmptyState, ErrorBlock, Icon, LoadingBlock } from '../../components/ui';
import { useAsync } from '../../hooks/useAsync';
import { useI18n } from '../../i18n/I18nProvider';
import { SnapshotCard } from './AdvisorPages';

// TODO(backend): advisor case view (mock data).
export function AdvisorCasePage() {
  const { t, fmtDate, fmtNumber } = useI18n();
  const { caseId = '' } = useParams();
  const { reloadCases } = useAdvisorData();
  const loaded = useAsync(() => ext.getAdvisorCase(caseId), [caseId]);
  const [kase, setKase] = useState<AdvisorCaseDetail | null>(null);
  const [note, setNote] = useState('');
  const [noteSaved, setNoteSaved] = useState(false);
  const [composing, setComposing] = useState(false);
  const [reply, setReply] = useState('');
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState(false);
  const noteId = useId();
  const replyId = useId();

  useEffect(() => {
    if (!loaded.data) return;
    setKase(loaded.data);
    setNote(loaded.data.private_note);
    setComposing(false);
    setReply('');
    reloadCases(); // opening a new case moves it to "In review"
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded.data]);

  const run = async (action: () => Promise<AdvisorCaseDetail | void>) => {
    setBusy(true);
    setActionError(false);
    try {
      const next = await action();
      if (next) setKase(next);
      reloadCases();
    } catch {
      setActionError(true);
    } finally {
      setBusy(false);
    }
  };

  const notFound = isApiError(loaded.error) && loaded.error.status === 404;

  return (
    <AdvisorShell>
      <nav aria-label="Breadcrumb" className="mb-4 text-sm text-muted">
        <Link to="/advisor/cases" className="hover:underline">{t('adv.breadcrumbCases')}</Link>
        <span className="mx-2">/</span>
        <span className="code text-ink">{caseId}</span>
      </nav>
      {loaded.loading && !kase && <LoadingBlock />}
      {notFound && <EmptyState title={t('adv.caseNotFound')} />}
      {loaded.error != null && !notFound && <ErrorBlock error={loaded.error} onRetry={loaded.reload} />}

      {kase && (
        <>
          <div className="mb-6">
            <div className="mb-2 flex flex-wrap items-center gap-3 text-sm text-muted">
              <CaseStatusChip status={kase.status} audience="advisor" />
              {kase.opened_at && <span>{t('adv.opened', { date: fmtDate(kase.opened_at, true) })}</span>}
            </div>
            <h1 dir="auto" className="text-start text-[26px] font-semibold leading-tight tracking-tight">
              {kase.issue}
            </h1>
            <p className="mt-1.5 text-muted">
              {t('adv.sentBy', { name: kase.student.display_name, date: fmtDate(kase.created_at, true) })}
            </p>
          </div>
          <p className="mb-5 flex gap-2 rounded-xl border border-line bg-subtle p-3.5 text-sm text-muted">
            <Icon name="lock" size={16} className="mt-0.5" />
            {t('adv.privacy')}
          </p>

          <div className="grid gap-5 lg:grid-cols-[1fr_340px]">
            <div className="space-y-5">
              <CaseSummaryCard kase={kase} showContext={false} />
              {kase.advisor_reply && (
                <section className="card p-5" aria-label={t('case.replyFrom', { name: kase.advisor_reply.advisor_name })}>
                  <p className="text-sm font-semibold">
                    {t('case.replyFrom', { name: kase.advisor_reply.advisor_name })}{' '}
                    <span className="font-normal text-muted">· {fmtDate(kase.advisor_reply.sent_at, true)}</span>
                  </p>
                  <p dir="auto" className="mt-1.5 whitespace-pre-wrap text-start">{kase.advisor_reply.text}</p>
                </section>
              )}
            </div>

            <div className="space-y-5">
              <SnapshotCard
                student={kase.student}
                fmtNumber={fmtNumber}
                footer={
                  <Link to={`/advisor/students/${kase.student.student_id}`} className="mt-4 inline-flex items-center gap-1 text-sm font-medium underline underline-offset-4">
                    {t('adv.openRecord')}
                    <Icon name="arrow" size={14} className="rtl:-scale-x-100" />
                  </Link>
                }
              />

              <section className="card space-y-4 p-5" aria-labelledby="yr-h">
                <h2 id="yr-h" className="font-semibold">{t('adv.yourReview')}</h2>
                <div>
                  <label htmlFor={noteId} className="block text-sm font-medium">{t('adv.privateNote')}</label>
                  <p className="mb-1.5 text-[12px] text-muted">{t('adv.privateNoteHint')}</p>
                  <textarea
                    id={noteId}
                    dir="auto"
                    rows={3}
                    value={note}
                    onChange={(e) => {
                      setNote(e.target.value);
                      setNoteSaved(false);
                    }}
                    onBlur={async () => {
                      if (note === kase.private_note) return;
                      await ext.savePrivateNote(kase.case_id, note).catch(() => setActionError(true));
                      setKase({ ...kase, private_note: note });
                      setNoteSaved(true);
                    }}
                    className="field resize-y text-start text-sm"
                  />
                  {noteSaved && <p className="mt-1 text-[12px] text-ok" role="status">{t('adv.noteSaved')}</p>}
                </div>

                {kase.status === 'REVIEWED' ? (
                  <div className="flex items-center justify-between gap-2 rounded-lg bg-ok-soft px-3 py-2.5">
                    <span className="flex items-center gap-2 font-medium text-ok">
                      <Icon name="check" />
                      {t('adv.reviewed')}
                    </span>
                    <Button size="sm" variant="ghost" disabled={busy} onClick={() => run(() => ext.setCaseReviewed(kase.case_id, false))}>
                      {t('adv.undo')}
                    </Button>
                  </div>
                ) : (
                  <Button className="w-full" disabled={busy} onClick={() => run(() => ext.setCaseReviewed(kase.case_id, true))}>
                    <Icon name="check" size={16} />
                    {t('adv.markReviewed')}
                  </Button>
                )}

                {!composing ? (
                  <Button variant="secondary" className="w-full" onClick={() => setComposing(true)}>
                    {t('adv.reply', { name: kase.student.first_name })}
                  </Button>
                ) : (
                  <div className="space-y-2">
                    <label htmlFor={replyId} className="block text-sm font-medium">{t('adv.replyLabel')}</label>
                    <textarea id={replyId} dir="auto" rows={4} autoFocus value={reply} onChange={(e) => setReply(e.target.value)} className="field resize-y text-start text-sm" />
                    <div className="flex gap-2">
                      <Button
                        size="sm"
                        disabled={busy || !reply.trim()}
                        onClick={() =>
                          run(async () => {
                            const next = await ext.replyToCase(kase.case_id, reply);
                            setComposing(false);
                            setReply('');
                            return next;
                          })
                        }
                      >
                        {t('adv.sendReply')}
                      </Button>
                      <Button size="sm" variant="secondary" disabled={busy} onClick={() => setComposing(false)}>
                        {t('common.cancel')}
                      </Button>
                    </div>
                  </div>
                )}
                {actionError && <Alert tone="danger">{t('err.generic')}</Alert>}
                <p className="text-[12px] text-muted">{t('adv.footer')}</p>
              </section>
            </div>
          </div>
        </>
      )}
    </AdvisorShell>
  );
}
