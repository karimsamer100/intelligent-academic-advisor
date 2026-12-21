import { useEffect, useId, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { isApiError, type AdvisorCaseDetail } from '../../api';
import { AdvisorShell, useAdvisorData } from '../../components/AdvisorLayout';
import { RecordAside, RecordLink, TONE } from '../../components/advisorParts';
import { AnswerText } from '../../components/chat';
import { TONES } from '../../components/chat';
import { EmptyCard, SCREEN_ICONS } from '../../components/screen';
import { Glyph, initialsOf } from '../../components/shell';
import { ErrorBlock } from '../../components/ui';
import { replyToCase, reviewReasonText, savePrivateNote, setCaseReviewed, useAdvisorCase } from '../../data';
import { useI18n } from '../../i18n/I18nProvider';
import { kindLabelKey, kindTone, sourceName, uniqueCitations } from '../../lib/answer';
import { caseLabel, repliesOf, waitingAge } from '../../lib/format';

export function AdvisorCasePage() {
  const { t, locale, fmtDate } = useI18n();
  const { caseId = '' } = useParams();
  const { reloadCases } = useAdvisorData();
  const loaded = useAdvisorCase(caseId);
  const [kase, setKase] = useState<AdvisorCaseDetail | null>(null);
  const [note, setNote] = useState('');
  const [noteSaved, setNoteSaved] = useState(false);
  const [reply, setReply] = useState('');
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState(false);
  const noteId = useId();
  const replyId = useId();

  useEffect(() => {
    if (!loaded.data) return;
    setKase(loaded.data);
    setNote(loaded.data.private_note);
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
  const saveNote = async () => {
    if (!kase || note === kase.private_note) return;
    // Only a confirmed save updates the stored note; on failure the text stays
    // "unsaved" so leaving the field again retries it.
    try {
      await savePrivateNote(kase.case_id, note);
    } catch {
      setNoteSaved(false);
      setActionError(true);
      return;
    }
    setActionError(false);
    setKase({ ...kase, private_note: note });
    setNoteSaved(true);
  };
  const done = kase?.status === 'REVIEWED';
  const sources = kase ? uniqueCitations(kase.citations) : [];
  const stTone = done ? TONE.ok : TONE.review;

  return (
    <AdvisorShell wide>
      <nav className="v-crumb" aria-label={t('av.crumb')}>
        <Link to="/advisor">{t('adv.queue')}</Link>
        <span className="k-flip inline-flex"><Glyph d={SCREEN_ICONS.chev} size={14} stroke={2} /></span>
        <span aria-current="page" dir="ltr">{t('av.caseId', { id: caseLabel(caseId) })}</span>
      </nav>
      {loaded.loading && !kase && <div role="status" aria-label={t('common.loading')} className="k-card k-pad"><span className="k-sk aa-skel" style={{ width: '50%', height: 14 }} /></div>}
      {notFound && <EmptyCard glyph={SCREEN_ICONS.warn} title={t('av.notFound')} text="" cta={t('adv.queue')} to="/advisor" />}
      {loaded.error != null && !notFound && <ErrorBlock error={loaded.error} onRetry={loaded.reload} />}

      {kase && (
        <div className="v-grid">
          <RecordAside student={kase.student} footer={<RecordLink studentId={kase.student.student_id} />} />
          <div className="flex flex-col gap-[18px]">
            <article className="k-card" aria-labelledby="v-t">
              <div className="v-sec">
                <div className="flex flex-wrap items-center gap-2.5">
                  <span className="k-chip" style={{ color: stTone.fg, background: stTone.bg, borderColor: stTone.line }}>
                    <span style={{ color: stTone.icon, display: 'inline-flex' }}><Glyph d={done ? SCREEN_ICONS.check : SCREEN_ICONS.clock} size={14} stroke={2} /></span>
                    <span>{done ? t('av.sDone') : t('av.sWaiting', { age: waitingAge(kase.created_at, locale) })}</span>
                  </span>
                  <span className="k-muted k-small">{t('av.sent', { date: fmtDate(kase.created_at) })}</span>
                </div>
                <h1 id="v-t" dir="auto" className="m-0 text-start text-2xl font-semibold leading-tight">{kase.issue}</h1>
                {kase.student_note && (
                  <div className="flex flex-col gap-1.5">
                    <p className="k-lab">{t('av.noteFromStudent')}</p>
                    <p dir="auto" className="m-0 whitespace-pre-wrap text-start" style={{ fontSize: 14.5 }}>{kase.student_note}</p>
                  </div>
                )}
                {kase.review_reasons.length > 0 && (
                  <div className="flex flex-col gap-1.5">
                    <p className="k-lab">{t('av.reasonsT')}</p>
                    <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
                      {kase.review_reasons.map((r) => (
                        <li key={r}>
                          <span className="k-chip" dir="auto" style={{ color: TONE.review.fg, background: TONE.review.bg, borderColor: TONE.review.line, whiteSpace: 'normal', height: 'auto', minHeight: 26, padding: '4px 10px', maxWidth: '100%' }}>{reviewReasonText(r)}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
              <div className="v-sec">
                <div className="flex items-center gap-2.5">
                  <span aria-hidden="true" className="grid shrink-0 place-items-center rounded-[7px] bg-primary text-white" style={{ width: 26, height: 26 }}>
                    <Glyph d="M3 9.5 12 5l9 4.5-9 4.5zM7 11.5V16c1.5 1.4 3.2 2 5 2s3.5-.6 5-2v-4.5" size={15} stroke={2.1} />
                  </span>
                  <strong style={{ fontSize: 14.5, fontWeight: 600 }}>{t('av.asst')}</strong>
                  <span className="k-muted k-small">{t('av.asstSub')}</span>
                </div>
                {kase.results.length > 0 && (
                  <ul className="v-chk">
                    {kase.results.map((r, i) => {
                      const tone = TONES[kindTone(r.kind)];
                      return (
                        <li key={i}>
                          <span className="o2-chip" style={{ color: tone.fg, background: tone.bg, borderColor: tone.line }}>
                            <Glyph d={tone.d} size={13} stroke={2} />
                            {t(kindLabelKey(r.kind))}
                          </span>
                          <strong dir="auto" style={{ fontSize: 14.5, fontWeight: 600, alignSelf: 'center' }}>{r.headline}</strong>
                        </li>
                      );
                    })}
                  </ul>
                )}
                <details>
                  <summary className="k-link" style={{ fontSize: 14, cursor: 'pointer' }}>{t('av.answerT')}</summary>
                  <div className="mt-2.5"><AnswerText answer={kase.assistant_answer} language={kase.answer_language} /></div>
                </details>
                {sources.length > 0 && (
                  <div className="flex flex-wrap gap-2">
                    {sources.map((c) => (
                      <span key={`${c.source_id}-${c.page}`} className="k-src">
                        <Glyph d={SCREEN_ICONS.doc} size={13} stroke={2} />
                        <span>{sourceName(c.source_id, locale)}{c.page != null ? `${locale === 'ar' ? '، ' : ', '}${t('chat.page', { page: c.page })}` : ''}</span>
                      </span>
                    ))}
                  </div>
                )}
              </div>
            </article>

            {repliesOf(kase).length > 0 && (
              <section className="k-card k-pad flex flex-col gap-4">
                {repliesOf(kase).map((r, i) => (
                  <div key={`${r.sent_at}-${i}`} className="flex flex-col gap-2">
                    <div className="flex items-center gap-2.5">
                      <span className="k-av" style={{ width: 28, height: 28, fontSize: 11.5, background: '#5A3B66' }} aria-hidden="true">{initialsOf(r.advisor_name)}</span>
                      <strong style={{ fontSize: 14.5 }}>{r.advisor_name}</strong>
                      <span className="k-muted k-small">{fmtDate(r.sent_at)}</span>
                    </div>
                    <div dir="auto" className="whitespace-pre-wrap text-start" style={{ background: '#F5EFF4', border: '1px solid #E3D3E0', borderRadius: 12, padding: '14px 16px', fontSize: 15 }}>{r.text}</div>
                  </div>
                ))}
              </section>
            )}

            <section className="k-card k-pad flex flex-col gap-4" aria-labelledby="v-r">
              <h2 className="k-sec" id="v-r">{t('av.replyT')}</h2>
              {!done && (
                <div className="k-field">
                  <label htmlFor={replyId}>{t('av.replyL', { name: kase.student.first_name })}</label>
                  <small id={`${replyId}-h`}>{t('av.replyH')}</small>
                  <textarea id={replyId} dir="auto" className="k-ta text-start" aria-describedby={`${replyId}-h`} style={{ minHeight: 120 }} value={reply} onChange={(e) => setReply(e.target.value)} />
                </div>
              )}
              <div className="k-field">
                <label htmlFor={noteId}>{t('av.noteL')}</label>
                <small id={`${noteId}-h`}>{t('av.noteH')}</small>
                <textarea id={noteId} dir="auto" className="k-ta text-start" aria-describedby={`${noteId}-h`} style={{ minHeight: 80, background: '#F5F6F9' }} value={note} onChange={(e) => { setNote(e.target.value); setNoteSaved(false); }} onBlur={saveNote} />
                {noteSaved && <small role="status" style={{ color: '#1E7A4C' }}>{t('av.saved')}</small>}
              </div>
              {actionError && <div role="alert" className="i-match" style={{ color: '#A62D24', background: '#FBEDEB', borderColor: '#E9BDB7' }}>{t('err.generic')}</div>}
              <div className="flex flex-wrap items-center gap-2.5">
                {!done && (
                  <button
                    type="button"
                    className="k-btn"
                    disabled={busy || !reply.trim()}
                    onClick={() => run(async () => { const next = await replyToCase(kase.case_id, reply); setReply(''); return next; })}
                  >
                    <Glyph d={SCREEN_ICONS.chat} size={16} stroke={2} />
                    <span>{t('av.send')}</span>
                  </button>
                )}
                {done ? (
                  <button type="button" className="k-btn2" disabled={busy} onClick={() => run(() => setCaseReviewed(kase.case_id, false))}>{t('av.reopen')}</button>
                ) : (
                  <button type="button" className="k-btn2" disabled={busy} onClick={() => run(() => setCaseReviewed(kase.case_id, true))}>{t('av.mark')}</button>
                )}
                {!done && <span className="k-guide" style={{ flex: 1, minWidth: 200 }}>{t('av.markH')}</span>}
              </div>
            </section>
            <p className="k-guide">{t('adv.privacy')}</p>
          </div>
        </div>
      )}
    </AdvisorShell>
  );
}
