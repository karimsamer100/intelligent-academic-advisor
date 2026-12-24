import { useEffect, useId, useState } from 'react';
import { Link, useLocation, useNavigate, useSearchParams } from 'react-router-dom';
import { isApiError, type ReviewCase } from '../../api';
import { useAuth } from '../../auth/AuthProvider';
import { EmptyCard, SCREEN_ICONS, Screen } from '../../components/screen';
import { Glyph } from '../../components/shell';
import { askAdvisor, useAssignedAdvisor, useSavedPlan } from '../../data';
import { useI18n } from '../../i18n/I18nProvider';
import type { MessageKey } from '../../i18n/en';
import { askRequestId, forgetAskRequest, readAskDraft, writeAskDraft } from '../../lib/askDraft';
import { charCount } from '../../lib/text';
import { caseLabel } from '../../lib/format';

const MAX = 1000;

const ERRORS: Record<string, MessageKey> = {
  NO_ADVISOR_ASSIGNED: 'ask.errNoAdvisor',
  OPEN_QUESTION_LIMIT: 'ad.errLimit',
  PLAN_NOT_SAVED: 'ad.errNoPlan',
  PLAN_CHANGED: 'ad.errPlanChanged',
};

/** Length of a text near or over its limit; nothing the student typed is ever cut. */
export function LengthNote({ length, max, fmt }: { length: number; max: number; fmt: (n: number) => string }) {
  const { t } = useI18n();
  if (length <= max * 0.9) return null;
  const over = length > max;
  return (
    <small role={over ? 'alert' : undefined} className="k-muted" style={over ? { color: '#A62D24' } : undefined}>
      {t(over ? 'ad.tooLong' : 'chat.counter', { n: fmt(length), max: fmt(max) })}
    </small>
  );
}

/** A question written straight to the advisor, with or without the saved plan. */
export function AskDirectPage() {
  const { t, locale, fmtNumber } = useI18n();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const advisor = useAssignedAdvisor(locale);
  const saved = useSavedPlan();
  const id = useId();
  const owner = useAuth().account?.account_id;
  /** A question the page before suggests; a draft already started wins. */
  const suggested = (useLocation().state as { ask?: string } | null)?.ask;
  const [text, setText] = useState(() => readAskDraft(owner) || suggested || '');
  const [withPlan, setWithPlan] = useState(params.get('plan') === '1');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MessageKey | null>(null);
  const [sent, setSent] = useState<ReviewCase | null>(null);
  const codes = saved.data?.course_codes ?? [];
  const attach = withPlan && codes.length > 0;
  const planFailed = saved.error != null && !saved.data && !(isApiError(saved.error) && saved.error.status === 404);
  const length = charCount(text.trim());
  const tooLong = length > MAX;
  const name = advisor.data?.name ?? t('mc.advGeneric');

  useEffect(() => writeAskDraft(owner, text), [owner, text]);

  const send = async () => {
    if (!text.trim()) {
      setError('ad.errEmpty');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const question = text.trim();
      const plan = attach ? { plan_course_codes: codes } : {};
      const request_id = askRequestId(owner, JSON.stringify([question, attach ? codes : null]));
      const created = await askAdvisor({ question, include_plan: attach, ...plan, request_id });
      writeAskDraft(owner, '');
      forgetAskRequest();
      setText('');
      setSent(created);
    } catch (err) {
      const code = isApiError(err) ? String(err.code) : '';
      if (code === 'PLAN_CHANGED') saved.refresh();
      if (code === 'REQUEST_ID_REUSED') forgetAskRequest();
      setError(ERRORS[code] ?? (isApiError(err) && err.status === 0 ? 'ad.errUnsure' : 'ask.error'));
    } finally {
      setBusy(false);
    }
  };

  if (sent)
    return (
      <Screen title={t('ad.title')}>
        <EmptyCard glyph={SCREEN_ICONS.check} title={t('ask.okT', { name })} text={`${t('ask.okP')} ${t('ask.caseId', { id: caseLabel(sent.case_id) })}`} cta={t('ask.toCases')} to={`/cases/${sent.case_id}`} />
      </Screen>
    );

  return (
    <Screen title={t('ad.title')} sub={t('ad.sub', { name })}>
      <section className="k-card k-pad flex flex-col gap-4">
        <div className="k-field">
          <label htmlFor={id}>{t('ad.qL')}</label>
          <small id={`${id}-h`}>{t('ad.qH')}</small>
          <textarea id={id} dir="auto" className="k-ta text-start" style={{ minHeight: 140 }} aria-describedby={`${id}-h`} aria-invalid={error === 'ad.errEmpty' || undefined} readOnly={busy} value={text} onChange={(e) => { setText(e.target.value); if (error === 'ad.errEmpty') setError(null); }} />
          <LengthNote length={length} max={MAX} fmt={fmtNumber} />
        </div>
        {advisor.none && <p role="status" className="i-match m-0" style={{ color: '#7F4A00', background: '#FBF1E1', borderColor: '#E7CB9D' }}>{t('ask.errNoAdvisor')}</p>}
        {planFailed && withPlan && (
          <div className="pb-note" role="alert" style={{ margin: 0 }}>
            <span>{t('pb.savedErrT')}. {t('ad.planErr')}</span>
            <button type="button" className="k-btn2" onClick={saved.reload}>{t('ad.planAgain')}</button>
            <button type="button" className="k-btn2" onClick={() => setWithPlan(false)}>{t('ad.planWithout')}</button>
          </div>
        )}
        {codes.length > 0 ? (
          <label className="ev-check">
            <input type="checkbox" checked={withPlan} onChange={(e) => setWithPlan(e.target.checked)} />
            <span>
              {t('ad.withPlan')}
              <small dir="ltr">{codes.join(', ')}</small>
            </span>
          </label>
        ) : (
          saved.data && <p className="k-muted k-small m-0">{t('ad.noPlan')} <Link className="k-link" to="/plan">{t('mc.plan')}</Link></p>
        )}
        {error && (
          <div role="alert" className="i-match" style={{ color: '#A62D24', background: '#FBEDEB', borderColor: '#E9BDB7' }}>
            <span style={{ display: 'inline-flex', color: '#C0362C', marginTop: 2 }}><Glyph d={SCREEN_ICONS.warn} size={16} stroke={2} /></span>
            <span>{t(error)}</span>
          </div>
        )}
        <div className="flex flex-wrap gap-2.5">
          <button type="button" className="k-btn" onClick={send} disabled={busy || advisor.none || tooLong || (withPlan && (saved.loading || planFailed))}>
            <Glyph d={SCREEN_ICONS.chat} size={16} stroke={2} />
            <span>{busy ? t('ask.sending') : t('ask.send')}</span>
          </button>
          <button type="button" className="k-btn2" onClick={() => navigate(-1)}>{t('ask.cancel')}</button>
        </div>
        <p className="k-guide m-0">{t('ad.sees')}</p>
      </section>
    </Screen>
  );
}
