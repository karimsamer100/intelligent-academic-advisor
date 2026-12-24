import { useEffect, useId, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import { isApiError, type AdvisorCaseDetail } from '../../api';
import { useAuth } from '../../auth/AuthProvider';
import { AdvisorShell, useAdvisorData } from '../../components/AdvisorLayout';
import { RecordAside, RecordLink, TONE } from '../../components/advisorParts';
import { AnswerText } from '../../components/chat';
import { TONES } from '../../components/chat';
import { AttachedPlan, Receipt, SourceButtons } from '../../components/evidence';
import { EmptyCard, SCREEN_ICONS } from '../../components/screen';
import { Glyph, initialsOf } from '../../components/shell';
import { ErrorBlock } from '../../components/ui';
import { getAdvisorCase, replyToCase, reviewReasonText, savePrivateNote, setCaseReviewed, useAdvisorCase } from '../../data';
import { useI18n } from '../../i18n/I18nProvider';
import { usePageTitle } from '../../hooks/usePageTitle';
import type { MessageKey } from '../../i18n/en';
import { verdictChip } from '../../lib/answer';
import { caseLabel, errorKey, repliesOf, waitingAge } from '../../lib/format';
import { readReplyDraft, writeReplyDraft } from '../../lib/replyDraft';
import { charCount } from '../../lib/text';

/** A reply went out, no answer came back, and the case could not be read again. */
class UnsureSent extends Error {}

const MAX_REPLY = 4000;

export function AdvisorCasePage() {
  const { caseId = '' } = useParams();
  // One view per case: what was typed, saved or still on its way never reaches another case.
  return <CaseView key={caseId} caseId={caseId} />;
}

function CaseView({ caseId }: { caseId: string }) {
  const { t, locale, fmtDate, fmtNumber } = useI18n();
  const { account } = useAuth();
  const owner = account?.account_id;
  const { refreshCases } = useAdvisorData();
  const loaded = useAdvisorCase(caseId);
  const [kase, setKase] = useState<AdvisorCaseDetail | null>(null);
  const [note, setNote] = useState('');
  const [noteState, setNoteState] = useState<'idle' | 'saved' | 'failed'>('idle');
  const [reply, setReplyText] = useState(() => readReplyDraft(owner, caseId));
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<MessageKey | null>(null);
  const noteId = useId();
  const replyId = useId();
  usePageTitle(t('av.caseId', { id: caseLabel(caseId) }));

  const setReply = (text: string) => {
    setReplyText(text);
    writeReplyDraft(owner, caseId, text);
  };

  useEffect(() => {
    if (!loaded.data) return;
    setKase(loaded.data);
    setNote(loaded.data.private_note);
    refreshCases(); // opening a new case moves it to "In review"
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [loaded.data]);

  /** Everything the server answered, except the note, which this page saves on its own. */
  const show = (next: AdvisorCaseDetail) => setKase((prev) => ({ ...next, private_note: prev?.private_note ?? next.private_note }));

  const run = async (action: () => Promise<AdvisorCaseDetail | void>) => {
    setBusy(true);
    setActionError(null);
    try {
      const next = await action();
      if (next) show(next);
      refreshCases();
    } catch (error) {
      setActionError(error instanceof UnsureSent ? 'av.replyUnsure' : errorKey(error));
    } finally {
      setBusy(false);
    }
  };

  const sendReply = async (current: AdvisorCaseDetail): Promise<AdvisorCaseDetail> => {
    let next: AdvisorCaseDetail;
    try {
      next = await replyToCase(current.case_id, reply);
    } catch (error) {
      if (!isApiError(error) || error.status !== 0) throw error;
      // No answer came back: the reply may still have arrived, so look before asking for it again.
      const now = await getAdvisorCase(current.case_id).catch(() => {
        throw new UnsureSent();
      });
      const replies = repliesOf(now);
      if (replies.length <= repliesOf(current).length || replies.at(-1)?.text !== reply.trim()) throw error;
      next = now;
    }
    setReply('');
    return next;
  };

  const notFound = isApiError(loaded.error) && loaded.error.status === 404;
  const saving = useRef<string | null>(null);
  const noteRef = useRef(note);
  noteRef.current = note;
  const saveNote = async () => {
    if (!kase || note === kase.private_note || saving.current === note) return;
    // Only a confirmed save updates the stored note; on failure the text stays
    // "unsaved" so leaving the field again retries it.
    saving.current = note;
    try {
      await savePrivateNote(kase.case_id, note);
      setKase((prev) => prev && { ...prev, private_note: note });
      // Text typed while it was saving is not saved yet.
      if (noteRef.current === note) setNoteState('saved');
    } catch {
      setNoteState('failed');
    } finally {
      saving.current = null;
    }
  };
  // Leaving the page while the note box still has the focus saves it too.
  const saveNoteRef = useRef(saveNote);
  saveNoteRef.current = saveNote;
  useEffect(() => () => void saveNoteRef.current(), []);

  const done = kase?.status === 'REVIEWED';
  const replied = !!kase && repliesOf(kase).length > 0;
  const stTone = done || replied ? TONE.ok : TONE.review;
  const replyLength = charCount(reply.trim());
  const tooLong = replyLength > MAX_REPLY;

  return (
    <AdvisorShell wide>
      <nav className="v-crumb" aria-label={t('av.crumb')}>
        <Link to="/advisor">{t('adv.queue')}</Link>
        <span className="k-flip inline-flex"><Glyph d={SCREEN_ICONS.chev} size={14} stroke={2} /></span>
        <span aria-current="page">{t('av.caseId', { id: caseLabel(caseId) })}</span>
      </nav>
      {loaded.loading && !kase && <div role="status" aria-label={t('common.loading')} className="k-card k-pad"><span className="k-sk aa-skel" style={{ width: '50%', height: 14 }} /></div>}
      {notFound && <EmptyCard glyph={SCREEN_ICONS.warn} title={t('av.notFound')} text="" cta={t('adv.queue')} to="/advisor" />}
      {loaded.error != null && !notFound && <ErrorBlock error={loaded.error} onRetry={loaded.reload} />}

      {kase && (
        <div className="v-grid">
          <RecordAside student={kase.student} footer={<><p className="k-why m-0 mb-2">{t('av.recNow')}</p><RecordLink studentId={kase.student.student_id} /></>} />
          <div className="flex flex-col gap-[18px]">
            <article className="k-card" aria-labelledby="v-t">
              <div className="v-sec">
                <div className="flex flex-wrap items-center gap-2.5">
                  <span className="k-chip" style={{ color: stTone.fg, background: stTone.bg, borderColor: stTone.line }}>
                    <span style={{ color: stTone.icon, display: 'inline-flex' }}><Glyph d={done || replied ? SCREEN_ICONS.check : SCREEN_ICONS.clock} size={14} stroke={2} /></span>
                    <span>{done ? t('av.sDone') : replied ? t('av.sReplied') : t('av.sWaiting', { age: waitingAge(kase.created_at, locale) })}</span>
                  </span>
                  <span className="k-muted k-small">{t('av.sent', { date: fmtDate(kase.created_at) })}</span>
                </div>
                <h1 id="v-t" dir="auto" className="aa-text m-0 whitespace-pre-wrap text-start text-2xl font-semibold leading-tight">{kase.issue}</h1>
                {kase.student_note && (
                  <div className="flex flex-col gap-1.5">
                    <p className="k-lab">{t('av.noteFromStudent')}</p>
                    <p dir="auto" className="aa-text m-0 whitespace-pre-wrap text-start" style={{ fontSize: 14.5 }}>{kase.student_note}</p>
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
              {kase.plan && <div className="v-sec"><AttachedPlan plan={kase.plan} /></div>}
              {kase.kind !== 'QUESTION' && <div className="v-sec">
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
                      const chip = verdictChip(r);
                      const tone = TONES[chip.tone];
                      return (
                        <li key={i}>
                          <span className="o2-chip" style={{ color: tone.fg, background: tone.bg, borderColor: tone.line }}>
                            <Glyph d={tone.d} size={13} stroke={2} />
                            {t(chip.key)}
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
                <SourceButtons citations={kase.citations} />
                <Receipt receipt={kase.receipt} />
              </div>}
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
                    <div dir="auto" className="aa-text whitespace-pre-wrap text-start" style={{ background: '#F5EFF4', border: '1px solid #E3D3E0', borderRadius: 12, padding: '14px 16px', fontSize: 15 }}>{r.text}</div>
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
                  <textarea id={replyId} dir="auto" className="k-ta text-start" aria-describedby={`${replyId}-h`} style={{ minHeight: 120 }} value={reply} readOnly={busy} onChange={(e) => setReply(e.target.value)} />
                  {replyLength > MAX_REPLY * 0.9 && (
                    <small role={tooLong ? 'alert' : undefined} className="k-muted" style={tooLong ? { color: '#A62D24' } : undefined}>
                      {tooLong ? t('av.tooLong', { n: fmtNumber(replyLength), max: fmtNumber(MAX_REPLY) }) : t('chat.counter', { n: fmtNumber(replyLength), max: fmtNumber(MAX_REPLY) })}
                    </small>
                  )}
                </div>
              )}
              {done && reply.trim() && <p role="status" className="i-match m-0">{t('av.draftClosed')}</p>}
              <div className="k-field">
                <label htmlFor={noteId}>{t('av.noteL')}</label>
                <small id={`${noteId}-h`}>{t('av.noteH')}</small>
                <textarea id={noteId} dir="auto" className="k-ta text-start" aria-describedby={`${noteId}-h`} style={{ minHeight: 80, background: '#F5F6F9' }} value={note} onChange={(e) => { setNote(e.target.value); setNoteState('idle'); }} onBlur={saveNote} />
                {noteState === 'saved' && <small role="status" style={{ color: '#1E7A4C' }}>{t('av.saved')}</small>}
                {noteState === 'failed' && <small role="alert" style={{ color: '#A62D24' }}>{t('av.noteErr')}</small>}
              </div>
              {actionError && <div role="alert" className="i-match" style={{ color: '#A62D24', background: '#FBEDEB', borderColor: '#E9BDB7' }}>{t(actionError)}</div>}
              <div className="flex flex-wrap items-center gap-2.5">
                {!done && (
                  <button
                    type="button"
                    className="k-btn"
                    disabled={busy || !reply.trim() || tooLong}
                    onClick={() => run(() => sendReply(kase))}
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
