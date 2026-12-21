import { useId, useState } from 'react';
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom';
import { isApiError, type ReviewCase } from '../../api';
import { TONES } from '../../components/chat';
import type { AskAdvisorState } from '../../components/cases';
import { Screen, SCREEN_ICONS } from '../../components/screen';
import { Glyph, initialsOf } from '../../components/shell';
import { createReviewCase, useAssignedAdvisor } from '../../data';
import { useI18n } from '../../i18n/I18nProvider';
import { caseLabel } from '../../lib/format';
import { kindLabelKey, kindTone, sourceName, uniqueCitations } from '../../lib/answer';

/** Full-screen "Ask my advisor": one send path, reached from a chat answer. */
export function AskAdvisorPage() {
  const { t, locale } = useI18n();
  const state = useLocation().state as AskAdvisorState | null;
  const advisor = useAssignedAdvisor(locale);
  const navigate = useNavigate();
  const noteId = useId();
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<false | 'ask.error' | 'ask.errDup' | 'ask.errGone' | 'ask.errNoAdvisor'>(false);
  const [sent, setSent] = useState<ReviewCase | null>(null);

  if (!state) return <Navigate to="/cases" replace />;
  const { question, verdicts, citations } = state;
  const name = advisor.data?.name ?? t('mc.advGeneric');
  const sources = uniqueCitations(citations);

  const send = async () => {
    setBusy(true);
    setError(false);
    try {
      const created = await createReviewCase({
        session_id: state.session_id,
        turn_index: state.turn_index,
        student_note: note.trim() || null,
      });
      setSent(created);
    } catch (err) {
      const status = isApiError(err) ? err.status : 0;
      if (isApiError(err) && err.code === 'NO_ADVISOR_ASSIGNED') setError('ask.errNoAdvisor');
      else setError(status === 409 ? 'ask.errDup' : status === 404 ? 'ask.errGone' : 'ask.error');
    } finally {
      setBusy(false);
    }
  };

  const side = (
    <>
      <h2 className="k-sec">{t('ask.toT')}</h2>
      <div className="a-to">
        <span className="k-av" style={{ background: '#5A3B66' }} aria-hidden="true">{advisor.data ? initialsOf(advisor.data.name) : <Glyph d={SCREEN_ICONS.person} size={16} />}</span>
        <div>
          <strong>{name}</strong>
          <span className="k-muted k-small">{t('ask.advRole')}</span>
        </div>
      </div>
      <p className="k-lab">{t('ask.withT')}</p>
      <ul className="a-sent">
        {[0, 1].map((i) => (
          <li key={i}>
            <span style={{ color: '#1E7A4C', display: 'inline-flex', marginTop: 3 }}><Glyph d={SCREEN_ICONS.check} size={14} stroke={2} /></span>
            <span>{t(`ask.with${i}` as 'ask.with0')}</span>
          </li>
        ))}
      </ul>
      <p className="k-lab">{t('ask.notT')}</p>
      <ul className="a-sent">
        {[0, 1].map((i) => (
          <li key={i}>
            <span style={{ color: '#5A657D', display: 'inline-flex', marginTop: 3 }}><Glyph d={SCREEN_ICONS.x} size={14} stroke={2} /></span>
            <span>{t(`ask.not${i}` as 'ask.not0')}</span>
          </li>
        ))}
      </ul>
    </>
  );

  if (sent)
    return (
      <Screen title={t('ask.title')}>
        <section className="k-card k-empty" role="status" aria-labelledby="a-ok">
          <span className="k-badge" style={{ background: '#E7F2EC', borderColor: '#B5D6C3', color: '#1E7A4C' }}>
            <Glyph d={SCREEN_ICONS.check} size={22} stroke={2} />
          </span>
          <h2 id="a-ok">{t('ask.okT', { name })}</h2>
          <p>{t('ask.okP')}</p>
          <span className="k-reg"><span dir="ltr">{t('ask.caseId', { id: caseLabel(sent.case_id) })}</span></span>
          <div className="flex flex-wrap gap-2.5">
            <Link className="k-btn" to="/cases" replace>{t('ask.toCases')}</Link>
            <Link className="k-btn2" to="/">{t('ask.toHome')}</Link>
          </div>
        </section>
      </Screen>
    );

  return (
    <Screen title={t('ask.title')} sub={t('ask.sub')} side={side}>
      <section className="k-card k-pad flex flex-col gap-3" aria-labelledby="a-q">
        <h2 className="k-sec" id="a-q">{t('ask.qT')}</h2>
        <p className="a-q" dir="auto">{question}</p>
      </section>
      <section className="k-card k-pad flex flex-col gap-3" aria-labelledby="a-f">
        <h2 className="k-sec" id="a-f">{t('ask.fT')}</h2>
        {verdicts.length === 0 && sources.length === 0 && <p className="m-0 k-muted">{t('ask.fNone')}</p>}
        {verdicts.length > 0 && (
          <ul className="a-chk">
            {verdicts.map((v, i) => {
              const tone = TONES[kindTone(v.kind)];
              return (
                <li key={i}>
                  <span className="o2-chip" style={{ color: tone.fg, background: tone.bg, borderColor: tone.line }}>
                    <Glyph d={tone.d} size={13} stroke={2} />
                    {t(kindLabelKey(v.kind))}
                  </span>
                  <strong style={{ fontSize: 14.5, fontWeight: 600, alignSelf: 'center' }} dir="auto">{v.headline}</strong>
                </li>
              );
            })}
          </ul>
        )}
        {sources.length > 0 && (
          <div className="flex flex-wrap gap-2">
            {sources.map((c) => (
              <span key={`${c.source_id}-${c.page}`} className="k-src">
                <Glyph d={SCREEN_ICONS.doc} size={13} stroke={2} />
                <span>{sourceName(c.source_id, locale)}</span>
              </span>
            ))}
          </div>
        )}
        <p className="k-guide">{t('app.disclaimer')}</p>
      </section>
      <section className="k-card k-pad flex flex-col gap-4">
        <div className="k-field">
          <label htmlFor={noteId}>{t('ask.noteL')}</label>
          <small id={`${noteId}-h`}>{t('ask.noteH')}</small>
          <textarea id={noteId} className="k-ta" aria-describedby={`${noteId}-h`} style={{ minHeight: 100 }} value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} />
        </div>
        {error && (
          <div role="alert" className="i-match" style={{ color: '#A62D24', background: '#FBEDEB', borderColor: '#E9BDB7' }}>
            <span style={{ display: 'inline-flex', color: '#C0362C', marginTop: 2 }}><Glyph d={SCREEN_ICONS.warn} size={16} stroke={2} /></span>
            <span>{t(error)}</span>
          </div>
        )}
        <div className="flex flex-wrap gap-2.5">
          <button type="button" className="k-btn" onClick={send} disabled={busy}>
            <Glyph d={SCREEN_ICONS.chat} size={16} stroke={2} />
            <span>{busy ? t('ask.sending') : t('ask.send')}</span>
          </button>
          <button type="button" className="k-btn2" onClick={() => navigate(-1)}>{t('ask.cancel')}</button>
        </div>
      </section>
    </Screen>
  );
}
