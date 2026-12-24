import { Link, useParams } from 'react-router-dom';
import type { ReviewCase } from '../../api';
import { AnswerText } from '../../components/chat';
import { AttachedPlan, Receipt, SourceButtons } from '../../components/evidence';
import { EmptyCard, SCREEN_ICONS, Screen } from '../../components/screen';
import { Glyph, initialsOf, useIsDesktop } from '../../components/shell';
import { ErrorBlock } from '../../components/ui';
import { useAssignedAdvisor, useMyCases } from '../../data';
import { useAutoRefresh } from '../../hooks/useAutoRefresh';
import { useI18n } from '../../i18n/I18nProvider';
import { caseLabel, num, repliesOf } from '../../lib/format';

type CaseState = 'replied' | 'waiting' | 'closed';

function stateOf(c: ReviewCase): CaseState {
  if (c.status === 'REVIEWED') return 'closed';
  return c.advisor_reply ? 'replied' : 'waiting';
}

const TONE: Record<CaseState, { fg: string; bg: string; line: string; icon: string; d: string }> = {
  replied: { fg: '#18663F', bg: '#E7F2EC', line: '#B5D6C3', icon: '#1E7A4C', d: SCREEN_ICONS.check },
  waiting: { fg: '#7F4A00', bg: '#FBF1E1', line: '#E7CB9D', icon: '#A86200', d: SCREEN_ICONS.clock },
  closed: { fg: '#353B49', bg: '#ECEEF3', line: '#D2D7E3', icon: '#5A657D', d: SCREEN_ICONS.check },
};

function StateChip({ state }: { state: CaseState }) {
  const { t } = useI18n();
  const tone = TONE[state];
  const label = state === 'replied' ? 'mc.sReplied' : state === 'waiting' ? 'mc.sWaiting' : 'mc.sClosed';
  return (
    <span className="k-chip" style={{ color: tone.fg, background: tone.bg, borderColor: tone.line }}>
      <span style={{ color: tone.icon, display: 'inline-flex' }}>
        <Glyph d={tone.d} size={14} stroke={2} />
      </span>
      <span>{t(label)}</span>
    </span>
  );
}

function CaseList({ cases, selectedId }: { cases: ReviewCase[]; selectedId: string | null }) {
  const { t, fmtDate } = useI18n();
  return (
    <section className="k-card" aria-label={t('mc.listLabel')} style={{ overflow: 'hidden' }}>
      {cases.map((c) => {
        const st = stateOf(c);
        const on = c.case_id === selectedId;
        const when = st === 'closed' ? t('mc.closed', { date: fmtDate(c.reviewed_at ?? c.created_at) }) : st === 'replied' ? t('mc.replied', { date: fmtDate(c.advisor_reply?.sent_at ?? c.created_at) }) : t('mc.sent', { date: fmtDate(c.created_at) });
        return (
          <Link key={c.case_id} to={`/cases/${c.case_id}`} className={`c-item${on ? ' on' : ''}`} aria-current={on ? 'page' : undefined}>
            <strong dir="auto" className="truncate text-start">{c.issue}</strong>
            <span className="m">
              <StateChip state={st} />
              <span>{when}</span>
            </span>
          </Link>
        );
      })}
    </section>
  );
}

function CaseDetail({ kase }: { kase: ReviewCase }) {
  const { t, locale, fmtNumber, fmtDate } = useI18n();
  const advisor = useAssignedAdvisor(locale);
  const st = stateOf(kase);
  const s = kase.student;
  const direct = kase.kind === 'QUESTION';
  const advisorName = kase.advisor_reply?.advisor_name ?? advisor.data?.name ?? t('mc.advGeneric');
  const snap = [
    direct ? null : t('mc.snapQ'),
    s.credits_completed !== null && s.gpa !== null
      ? t('mc.snapRecord', { credits: num(s.credits_completed, fmtNumber), gpa: fmtNumber(s.gpa, 2) })
      : s.gpa !== null
        ? t('mc.snapGpa', { gpa: fmtNumber(s.gpa, 2) })
        : null,
  ].filter((x): x is string => x !== null);
  return (
    <article className="k-card c-det" aria-labelledby="c-title">
      <header className="c-dh">
        <h2 id="c-title" dir="auto" className="text-start">{kase.issue}</h2>
        <div className="m">
          <StateChip state={st} />
          <span>
            <span dir="ltr">{caseLabel(kase.case_id)}</span> · {t('mc.sent', { date: fmtDate(kase.created_at) })}
          </span>
        </div>
      </header>
      <div className="c-step">
        <div className="who">
          <span className="k-av" style={{ width: 28, height: 28, fontSize: 11.5 }} aria-hidden="true">{initialsOf(s.display_name)}</span>
          <span>{t('mc.you')}</span>
          <small>{fmtDate(kase.created_at)}</small>
        </div>
        <p dir="auto" className="c-bub whitespace-pre-wrap text-start">{kase.issue}</p>
        {kase.student_note && (
          <p dir="auto" className="aa-text k-small k-muted m-0 whitespace-pre-wrap text-start">{t('mc.yourNote', { note: kase.student_note })}</p>
        )}
        {kase.plan && <AttachedPlan plan={kase.plan} />}
      </div>
      {!direct && <div className="c-step">
        <div className="who">
          <span aria-hidden="true" className="relative grid shrink-0 place-items-center rounded-[7px] bg-primary text-white" style={{ width: 26, height: 26 }}>
            <Glyph d="M3 9.5 12 5l9 4.5-9 4.5zM7 11.5V16c1.5 1.4 3.2 2 5 2s3.5-.6 5-2v-4.5" size={15} stroke={2.1} />
          </span>
          <span>{t('mc.assistant')}</span>
          <small>{t('mc.guidance')}</small>
        </div>
        <AnswerText answer={kase.assistant_answer} language={kase.answer_language} />
        <SourceButtons citations={kase.citations} />
        <Receipt receipt={kase.receipt} />
      </div>}
      <div className="c-step">
        <div className="who"><span>{t('mc.sentT')}</span></div>
        <ul className="c-snap">
          {snap.map((line) => (
            <li key={line}>
              <span style={{ color: '#5A657D', display: 'inline-flex', marginTop: 3 }}><Glyph d={SCREEN_ICONS.check} size={14} stroke={2} /></span>
              <span>{line}</span>
            </li>
          ))}
        </ul>
      </div>
      <div className="c-step">
        {repliesOf(kase).length > 0 ? (
          <div className="flex flex-col gap-3">
            {repliesOf(kase).map((r, i) => (
              <div key={`${r.sent_at}-${i}`}>
                <div className="who">
                  <span className="k-av" style={{ width: 28, height: 28, fontSize: 11.5, background: '#5A3B66' }} aria-hidden="true">{initialsOf(r.advisor_name)}</span>
                  <span>{t('mc.adv', { name: r.advisor_name })}</span>
                  <small>{fmtDate(r.sent_at)}</small>
                </div>
                <div className="c-reply"><p dir="auto" className="whitespace-pre-wrap text-start">{r.text}</p></div>
              </div>
            ))}
          </div>
        ) : (
          <div className="c-wait">
            <span style={{ display: 'inline-flex', color: '#A86200', marginTop: 2 }}><Glyph d={SCREEN_ICONS.clock} size={16} stroke={2} /></span>
            <span>{t('mc.waitText', { name: advisorName })}</span>
          </div>
        )}
      </div>
      <div className="c-act">
        <Link className="k-btn" to="/" state={{ fresh: Date.now() }}>{t('mc.followUp')}</Link>
        <Link className="k-btn2" to="/plan">{t('mc.plan')}</Link>
      </div>
    </article>
  );
}

/** My cases: the questions you sent to your advisor. Split view on desktop, list then detail on a phone. */
export function CasesPage() {
  const { t } = useI18n();
  const { caseId } = useParams();
  const desktop = useIsDesktop();
  const mine = useMyCases();
  useAutoRefresh(mine.refresh);

  if (mine.error != null && !mine.data)
    return (
      <Screen title={t('mc.title')} sub={t('mc.sub')}>
        <ErrorBlock error={mine.error} onRetry={mine.reload} />
      </Screen>
    );
  if (!mine.data)
    return (
      <Screen title={t('mc.title')} sub={t('mc.sub')}>
        <div role="status" aria-label={t('common.loading')} className="k-card k-pad flex flex-col gap-3">
          <span className="k-sk aa-skel" style={{ width: '60%', height: 14 }} />
          <span className="k-sk aa-skel" style={{ width: '40%', height: 12 }} />
        </div>
      </Screen>
    );

  const cases = [...mine.data].sort((a, b) => b.created_at.localeCompare(a.created_at));
  if (cases.length === 0)
    return (
      <Screen title={t('mc.title')} sub={t('mc.sub')}>
        <EmptyCard glyph={SCREEN_ICONS.person} title={t('mc.emptyT')} text={t('mc.emptyP')} cta={t('mc.emptyCta')} to="/cases/ask" />
      </Screen>
    );

  const askButton = <Link className="k-btn" to="/cases/ask">{t('ad.cta')}</Link>;
  const picked = cases.find((c) => c.case_id === caseId) ?? null;
  const unknown = !!caseId && !picked;
  const selected = picked ?? (desktop && !unknown ? cases[0] : null);
  const notFound = <p role="alert" className="k-card k-pad m-0">{t('mc.notFound')}</p>;

  if (!desktop) {
    return (
      <Screen title={t('mc.title')} sub={picked ? undefined : t('mc.sub')} actions={askButton}>
        {picked ? (
          <>
            <Link to="/cases" className="k-btn2 self-start" style={{ minHeight: 40 }}>
              <span className="k-flip inline-flex"><Glyph d={SCREEN_ICONS.back} size={16} stroke={2} /></span>
              {t('mc.back')}
            </Link>
            <CaseDetail kase={picked} />
            <p className="k-guide">{t('app.disclaimer')}</p>
          </>
        ) : (
          <>
            {unknown && notFound}
            <CaseList cases={cases} selectedId={null} />
          </>
        )}
      </Screen>
    );
  }

  return (
    <Screen title={t('mc.title')} sub={t('mc.sub')} actions={askButton}>
      <div className="grid items-start gap-[18px]" style={{ gridTemplateColumns: '340px 1fr' }}>
        <CaseList cases={cases} selectedId={selected?.case_id ?? null} />
        <div className="flex flex-col gap-3">
          {selected ? <CaseDetail kase={selected} /> : notFound}
          <p className="k-guide">{t('app.disclaimer')}</p>
        </div>
      </div>
    </Screen>
  );
}
