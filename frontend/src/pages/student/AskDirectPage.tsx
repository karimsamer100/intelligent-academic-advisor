import { useEffect, useId, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { isApiError, type ReviewCase } from '../../api';
import { EmptyCard, SCREEN_ICONS, Screen } from '../../components/screen';
import { Glyph } from '../../components/shell';
import { askAdvisor, useAssignedAdvisor, useSavedPlan } from '../../data';
import { useI18n } from '../../i18n/I18nProvider';
import type { MessageKey } from '../../i18n/en';
import { caseLabel } from '../../lib/format';

const DRAFT = 'aa.askDraft.v1';
const MAX = 1000;

function readDraft(): string {
  try {
    return window.sessionStorage.getItem(DRAFT) ?? '';
  } catch {
    return '';
  }
}

const ERRORS: Record<string, MessageKey> = {
  NO_ADVISOR_ASSIGNED: 'ask.errNoAdvisor',
  OPEN_QUESTION_LIMIT: 'ad.errLimit',
  PLAN_NOT_SAVED: 'ad.errNoPlan',
};

/** A question written straight to the advisor, with or without the saved plan. */
export function AskDirectPage() {
  const { t, locale } = useI18n();
  const [params] = useSearchParams();
  const navigate = useNavigate();
  const advisor = useAssignedAdvisor(locale);
  const saved = useSavedPlan();
  const id = useId();
  const [text, setText] = useState(readDraft);
  const [withPlan, setWithPlan] = useState(params.get('plan') === '1');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<MessageKey | null>(null);
  const [sent, setSent] = useState<ReviewCase | null>(null);
  const codes = saved.data?.course_codes ?? [];
  const attach = withPlan && codes.length > 0;
  const name = advisor.data?.name ?? t('mc.advGeneric');

  useEffect(() => {
    try {
      window.sessionStorage.setItem(DRAFT, text);
    } catch {
      /* storage unavailable: the text lasts until the page closes */
    }
  }, [text]);

  const send = async () => {
    if (!text.trim()) {
      setError('ad.errEmpty');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const created = await askAdvisor({ question: text.trim(), include_plan: attach });
      setText('');
      setSent(created);
    } catch (err) {
      setError((isApiError(err) && ERRORS[String(err.code)]) || 'ask.error');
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
          <textarea id={id} dir="auto" className="k-ta text-start" style={{ minHeight: 140 }} aria-describedby={`${id}-h`} aria-invalid={error === 'ad.errEmpty' || undefined} maxLength={MAX} value={text} onChange={(e) => { setText(e.target.value); if (error === 'ad.errEmpty') setError(null); }} />
        </div>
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
          <button type="button" className="k-btn" onClick={send} disabled={busy || (withPlan && saved.loading)}>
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
