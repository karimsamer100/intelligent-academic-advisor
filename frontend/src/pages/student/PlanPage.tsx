import { useState } from 'react';
import { Link } from 'react-router-dom';
import { EmptyCard, SCREEN_ICONS, Screen } from '../../components/screen';
import { Glyph } from '../../components/shell';
import { useStudentData } from '../../components/StudentLayout';
import { usePlanNextTerm, type PlanNextTerm } from '../../data';
import { useI18n } from '../../i18n/I18nProvider';
import { regulationYear } from '../../lib/format';

const OK = { fg: '#18663F', bg: '#E7F2EC', line: '#B5D6C3', icon: '#1E7A4C' };
const WAIT = { fg: '#7F4A00', bg: '#FBF1E1', line: '#E7CB9D', icon: '#A86200' };

// TODO(backend): Plan next term needs the Planning Engine: eligible / blocked / passed per course, and a
// plan check (hour limits, overload, prerequisites) returned by the backend. The frontend only adds up the
// hours the student picked and never judges the plan. Real mode shows the unavailable state.
export function PlanPage() {
  const { t, locale, fmtNumber } = useI18n();
  const { summary } = useStudentData();
  const plan = usePlanNextTerm(locale);
  const [sel, setSel] = useState<string[]>([]);
  const toggle = (code: string) => setSel((s) => (s.includes(code) ? s.filter((c) => c !== code) : [...s, code]));
  const reg = regulationYear(summary?.regulation);

  if (!plan.data)
    return (
      <Screen title={t('plan.title')}>
        <EmptyCard glyph={SCREEN_ICONS.download} title={t('pl.emptyT')} text={t('pl.emptyP')} cta={t('pl.emptyCta')} to="/import" />
      </Screen>
    );
  return <PlanBody plan={plan.data} reg={reg} sel={sel} toggle={toggle} t={t} fmtNumber={fmtNumber} />;
}

type Tr = ReturnType<typeof useI18n>['t'];

function hoursText(t: Tr, fmtNumber: (n: number) => string, n: number) {
  return n === 1 ? t('pl.hour') : t('pl.hours', { n: fmtNumber(n) });
}

function PlanBody({ plan, reg, sel, toggle, t, fmtNumber }: { plan: PlanNextTerm; reg: string; sel: string[]; toggle: (c: string) => void; t: Tr; fmtNumber: (n: number) => string }) {
  const chosen = plan.open.filter((c) => sel.includes(c.code));
  const total = chosen.reduce((a, c) => a + c.credits, 0);
  const codes = chosen.map((c) => c.code).join(', ');
  // Both buttons send the plan to the chat. The student asks the advisor from that answer's banner.
  const question = chosen.length ? t('pl.checkQ', { term: plan.term, codes }) : t('pl.checkQNone', { term: plan.term });
  const checkState = { fresh: Date.now(), ask: question };
  const passedHours = plan.passed.reduce((a, c) => a + c.credits, 0);
  const sub = plan.registrationOpens ? t('pl.subOpens', { date: plan.registrationOpens, reg }) : t('pl.sub', { reg });

  const side = (
    <>
      <h2 className="k-sec">{t('pl.yourPlan')}</h2>
      <div className="p2-big">
        <strong className="p2-n">{fmtNumber(total)}</strong>
        <span>{t('pl.hoursChosen')}</span>
      </div>
      <Link className="k-btn" to="/" state={checkState}>{t('pl.check')}</Link>
      {chosen.length === 0 ? (
        <p className="k-small k-muted">{t('pl.empty')}</p>
      ) : (
        <ul className="p2-list" aria-label={t('pl.chosen')}>
          {chosen.map((c) => (
            <li key={c.code}>
              <span className="n">{c.name}</span>
              <span className="h">{hoursText(t, fmtNumber, c.credits)}</span>
              <button type="button" className="p2-x" aria-label={t('pl.remove', { name: c.name })} onClick={() => toggle(c.code)}>
                <Glyph d="M6 6l12 12M18 6L6 18" size={16} stroke={2} />
              </button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-col gap-2" style={{ marginTop: 'auto' }}>
        <Link className="k-btn2" to="/" state={checkState}>{t('pl.advisor')}</Link>
        <p className="k-guide" style={{ marginTop: 4 }}>{t('app.disclaimer')}</p>
      </div>
    </>
  );

  const bar = (
    <div className="p2-bar">
      <div className="tx">
        <strong className="p2-ml">{t('pl.mline', { n: fmtNumber(total), c: fmtNumber(chosen.length) })}</strong>
      </div>
      <Link className="k-btn" to="/" state={checkState} style={{ padding: '0 14px' }}>{t('pl.checkShort')}</Link>
    </div>
  );

  const askLink = (name: string, code: string) => (
    <Link className="p2-ask" to="/" state={{ fresh: Date.now(), ask: t('pl.askQ', { name, code, term: plan.term }) }} aria-label={t('pl.askAbout', { name })}>
      <Glyph d={SCREEN_ICONS.chat} size={14} stroke={2} />
      <span>{t('pl.ask')}</span>
    </Link>
  );

  return (
    <Screen title={t('pl.title', { term: plan.term })} sub={sub} side={side} sideMobile={false} bar={bar}>
      <section className="p2-grp" aria-labelledby="g-ok">
        <div className="p2-gh">
          <span className="p2-chip" style={{ color: OK.fg, background: OK.bg, borderColor: OK.line }}>
            <Glyph d={SCREEN_ICONS.check} size={14} stroke={2} />
            <span id="g-ok">{t('pl.gOk')}</span>
          </span>
          <span className="ct">{t('pl.courses', { n: fmtNumber(plan.open.length) })}</span>
          <span className="sp" />
          <small className="max-lg:hidden">{t('pl.gOkHint')}</small>
        </div>
        {plan.open.map((c) => {
          const on = sel.includes(c.code);
          return (
            <div key={c.code} className={`p2-row${on ? ' sel' : ''}`}>
              <button type="button" className={`p2-cb${on ? ' on' : ''}`} role="checkbox" aria-checked={on} aria-label={t(on ? 'pl.remove' : 'pl.add', { name: c.name })} onClick={() => toggle(c.code)}>
                {on && <Glyph d="M5 12.5l4.5 4.5L19 7.5" size={14} stroke={2.6} />}
              </button>
              <div className="p2-nm"><strong className="p2-cn">{c.name}</strong><span dir="ltr">{c.code}</span></div>
              <div className="p2-side" style={{ gridRow: 'span 2' }}>
                <span className="p2-hrs">{hoursText(t, fmtNumber, c.credits)}</span>
                {askLink(c.name, c.code)}
              </div>
              <p className="p2-why">
                <span style={{ color: c.conditional ? WAIT.icon : OK.icon, display: 'inline-flex' }}><Glyph d={c.conditional ? SCREEN_ICONS.clock : SCREEN_ICONS.check} size={14} stroke={2} /></span>
                <span>{c.why}</span>
              </p>
            </div>
          );
        })}
      </section>

      <section className="p2-grp" aria-labelledby="g-no">
        <div className="p2-gh">
          <span className="p2-chip" style={{ color: '#A62D24', background: '#FBEDEB', borderColor: '#E9BDB7' }}>
            <Glyph d={SCREEN_ICONS.x} size={14} stroke={2} />
            <span id="g-no">{t('pl.gNo')}</span>
          </span>
          <span className="ct">{t('pl.courses', { n: fmtNumber(plan.blocked.length) })}</span>
          <span className="sp" />
          <small className="max-lg:hidden">{t('pl.gNoHint')}</small>
        </div>
        {plan.blocked.map((c) => (
          <div key={c.code} className="p2-row">
            <span className="p2-lock"><Glyph d={SCREEN_ICONS.lock} size={16} stroke={2} /></span>
            <div className="p2-nm"><strong className="p2-cn">{c.name}</strong><span dir="ltr">{c.code}</span></div>
            <div className="p2-side" style={{ gridRow: 'span 2' }}>
              <span className="p2-hrs">{hoursText(t, fmtNumber, c.credits)}</span>
              {askLink(c.name, c.code)}
            </div>
            <p className="p2-why" style={{ color: '#A62D24' }}>
              <span style={{ color: '#C0362C', display: 'inline-flex' }}><Glyph d={SCREEN_ICONS.lock} size={14} stroke={2} /></span>
              <span><strong style={{ fontWeight: 600 }}>{t('pl.missing')}</strong> {c.missing}</span>
            </p>
          </div>
        ))}
      </section>

      <details className="p2-grp p2-passed">
        <summary>
          <span className="p2-chip" style={{ color: '#3B3E43', background: '#F3F3F1', borderColor: '#DCDCD7' }}>
            <Glyph d={SCREEN_ICONS.check} size={14} stroke={2} />
            <span>{t('pl.gPassed')}</span>
          </span>
          <span className="ct" style={{ fontSize: 13, color: '#686B70' }}>{t('pl.coursesHours', { n: fmtNumber(plan.passed.length), h: fmtNumber(passedHours) })}</span>
          <span style={{ flex: 1 }} />
          <span className="chev inline-flex"><Glyph d={SCREEN_ICONS.chev} size={14} stroke={2.4} /></span>
        </summary>
        <div className="p2-pl">
          {plan.passed.map((c) => (
            <div key={c.code}>
              <span>{c.name} <span dir="ltr" style={{ color: '#686B70', fontSize: 12.5 }}>{c.code}</span></span>
              <span style={{ fontWeight: 600 }}>{c.grade}</span>
            </div>
          ))}
        </div>
      </details>
      <p className="k-guide lg:hidden">{t('app.disclaimer')}</p>
    </Screen>
  );
}
