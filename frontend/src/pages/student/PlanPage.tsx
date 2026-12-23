import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { isApiError, type PlanCheckResult, type PlanCourse } from '../../api';
import { EmptyCard, SCREEN_ICONS, Screen } from '../../components/screen';
import { Glyph } from '../../components/shell';
import { useStudentData } from '../../components/StudentLayout';
import { ErrorBlock } from '../../components/ui';
import { checkPlan, savePlan, setCurrentCourses, useCurrentCourses, usePlanOptions, useSavedPlan } from '../../data';
import { useI18n } from '../../i18n/I18nProvider';
import { regulationYear } from '../../lib/format';
import { blockedInPicker } from '../../lib/planCourse';

const OK = { fg: '#18663F', bg: '#E7F2EC', line: '#B5D6C3', icon: '#1E7A4C' };
const WAIT = { fg: '#7F4A00', bg: '#FBF1E1', line: '#E7CB9D', icon: '#A86200' };
const NO = { fg: '#A62D24', bg: '#FBEDEB', line: '#E9BDB7', icon: '#C0362C' };

/** A normal R23 term is about six courses (18 hours); the student can add slots up to the backend's limit. */
const DEFAULT_SLOTS = 6;

type Tr = ReturnType<typeof useI18n>['t'];
type Group = 'ok' | 'cond' | 'review' | 'no';

function hoursLabel(t: Tr, fmtNumber: (v: number) => string, n: number): string {
  return n === 1 ? t('pl.hour1') : t('pl.hours', { n: fmtNumber(n) });
}

function groupOf(status: string): Group {
  if (status === 'ELIGIBLE') return 'ok';
  if (status === 'CONDITIONAL') return 'cond';
  // UNSUPPORTED means the engine cannot decide (missing data), not "not allowed".
  if (status === 'NOT_ELIGIBLE') return 'no';
  return 'review';
}
const TONE_OF: Record<Group, typeof OK> = { ok: OK, cond: WAIT, review: WAIT, no: NO };

/** One line saying why a course is not simply open. */
function whyText(t: Tr, c: PlanCourse): string {
  if (c.if_passed?.length) return t('pb.ifPassed', { codes: c.if_passed.join(', ') });
  if (c.missing.length) {
    const together = c.missing.every((code) => c.with_same_term?.includes(code));
    return t(together ? 'pb.needsOrWith' : 'pb.needs', { codes: c.missing.join(', ') });
  }
  if (groupOf(c.status) === 'review') return t(c.reasons?.includes('UNSUPPORTED_RULE') ? 'pb.why.unsupported' : 'pb.why.data');
  return '';
}

function opensText(t: Tr, fmtNumber: (v: number) => string, codes: string[]): string {
  const shown = codes.length > 4 ? `${codes.slice(0, 4).join(', ')}…` : codes.join(', ');
  return codes.length === 1 ? t('pb.opens1', { codes: shown }) : t('pb.opens', { n: fmtNumber(codes.length), codes: shown });
}

type SaveState = 'idle' | 'saving' | 'saved' | 'error';

/** Saves the plan shortly after each change, one save at a time, newest last. */
function usePlanDraft() {
  const [state, setState] = useState<SaveState>('idle');
  const waiting = useRef<string[] | null>(null);
  const timer = useRef(0);
  const running = useRef<Promise<boolean>>(Promise.resolve(true));
  const failed = useRef(false);

  const flush = useCallback((): Promise<boolean> => {
    window.clearTimeout(timer.current);
    running.current = running.current.then(async () => {
      const codes = waiting.current;
      if (!codes) return !failed.current;
      waiting.current = null;
      setState('saving');
      try {
        await savePlan(codes);
        failed.current = false;
        if (!waiting.current) setState('saved');
        return true;
      } catch {
        failed.current = true;
        waiting.current ??= codes; // "Save again" retries this plan
        setState('error');
        return false;
      }
    });
    return running.current;
  }, []);
  const change = (codes: string[]) => {
    waiting.current = codes;
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => void flush(), 500);
  };
  // Leaving the page saves what is still waiting.
  useEffect(() => () => void (waiting.current && flush()), [flush]);
  return { state, change, flush };
}

function StatusChip({ status, t }: { status: string; t: Tr }) {
  const g = groupOf(status);
  const tone = TONE_OF[g];
  return (
    <span className="p2-chip pb-chip" style={{ color: tone.fg, background: tone.bg, borderColor: tone.line }}>
      <Glyph d={g === 'ok' ? SCREEN_ICONS.check : g === 'no' ? SCREEN_ICONS.lock : SCREEN_ICONS.flag} size={12} stroke={2} />
      <span>{t(`pb.st.${g}` as 'pb.st.ok')}</span>
    </span>
  );
}

/**
 * Plan next term as a board: one column of course slots. Clicking an empty slot
 * opens a picker with the courses the backend lists for the student; eligibility
 * comes from the deterministic Planning Engine, never from the frontend.
 */
export function PlanPage() {
  const { t, fmtNumber } = useI18n();
  const { summary } = useStudentData();
  const options = usePlanOptions();
  const current = useCurrentCourses();
  const saved = useSavedPlan();
  const draft = usePlanDraft();
  const navigate = useNavigate();
  const [slots, setSlots] = useState<Array<string | null>>(() => Array(DEFAULT_SLOTS).fill(null));
  const [picking, setPicking] = useState<number | 'now' | null>(null);
  const [savingNow, setSavingNow] = useState(false);
  const [nowError, setNowError] = useState(false);
  const [result, setResult] = useState<PlanCheckResult | null>(null);
  const [checking, setChecking] = useState(false);
  const [checkError, setCheckError] = useState(false);
  const reg = regulationYear(summary?.regulation);

  const byCode = useMemo(() => new Map((options.data?.courses ?? []).map((c) => [c.code, c])), [options.data]);
  const chosen = slots.filter((c): c is string => c !== null).map((c) => byCode.get(c)).filter((c): c is PlanCourse => !!c);
  const hours = chosen.reduce((a, c) => a + (c.credit_hours ?? 0), 0);
  const max = options.data?.max_courses ?? 8;

  // Any change to the plan makes the last check stale.
  const revision = useRef(0);
  const update = (next: Array<string | null>) => {
    revision.current += 1;
    setSlots(next);
    draft.change(next.filter((c): c is string => c !== null));
    setResult(null);
    setCheckError(false);
  };
  const put = (index: number, code: string) => update(slots.map((s, i) => (i === index ? code : s)));
  const clear = (index: number) => update(slots.map((s, i) => (i === index ? null : s)));

  // Put the saved plan back once, leaving out courses no longer on offer (passed since).
  const restored = useRef(false);
  useEffect(() => {
    if (restored.current || !options.data || !saved.data) return;
    restored.current = true;
    const kept = saved.data.course_codes.filter((c) => byCode.has(c));
    if (kept.length) setSlots((now) => (now.some(Boolean) ? now : [...kept, ...Array(Math.max(0, DEFAULT_SLOTS - kept.length)).fill(null)]));
  }, [options.data, saved.data, byCode]);

  const sendToAdvisor = async () => {
    if (await draft.flush()) navigate('/cases/ask?plan=1');
  };

  const nowCodes = (current.data?.courses ?? []).map((c) => c.code);
  const saveNow = async (codes: string[]) => {
    setSavingNow(true);
    setNowError(false);
    try {
      await setCurrentCourses(codes);
      // What is open next term depends on this list, so the board is read again.
      // Unchanged slots are not written: the saved plan may not be on screen yet.
      if (slots.some((s) => s && codes.includes(s))) update(slots.map((s) => (s && codes.includes(s) ? null : s)));
      else {
        revision.current += 1;
        setResult(null);
      }
      current.reload();
      options.reload();
    } catch {
      setNowError(true);
    } finally {
      setSavingNow(false);
    }
  };

  const runCheck = async () => {
    // A reply for a plan the student has since edited is dropped, never shown.
    const asked = revision.current;
    setChecking(true);
    setCheckError(false);
    try {
      const res = await checkPlan(chosen.map((c) => c.code));
      if (asked === revision.current) setResult(res);
    } catch {
      if (asked === revision.current) setCheckError(true);
    } finally {
      setChecking(false);
    }
  };

  if (options.error) {
    if (isApiError(options.error) && options.error.status === 404)
      return (
        <Screen title={t('plan.title')}>
          <EmptyCard glyph={SCREEN_ICONS.download} title={t('pl.emptyT')} text={t('pl.emptyP')} cta={t('pl.emptyCta')} to="/import" />
        </Screen>
      );
    return (
      <Screen title={t('plan.title')}>
        <ErrorBlock error={options.error} onRetry={options.reload} />
      </Screen>
    );
  }

  const hoursText = (n: number) => hoursLabel(t, fmtNumber, n);
  const coursesText = (n: number) => (n === 1 ? t('pl.course1') : t('pl.courses', { n: fmtNumber(n) }));
  const codes = chosen.map((c) => c.code).join(', ');
  const askState = { fresh: Date.now(), ask: chosen.length ? t('pb.askQ', { codes }) : t('pb.askQNone') };

  const side = (
    <>
      <h2 className="k-sec">{t('pl.yourPlan')}</h2>
      <div className="p2-big">
        <strong className="p2-n">{fmtNumber(hours)}</strong>
        <span>{t('pb.hoursIn', { c: coursesText(chosen.length) })}</span>
      </div>
      <button type="button" className="k-btn" onClick={runCheck} disabled={!chosen.length || checking}>
        {checking ? t('pb.checking') : t('pb.check')}
      </button>
      {checkError && <p role="alert" className="k-small" style={{ color: NO.fg, margin: 0 }}>{t('pb.checkErr')}</p>}
      {result && <CheckResult result={result} t={t} fmtNumber={fmtNumber} />}
      <div className="flex flex-col gap-2" style={{ marginTop: 'auto' }}>
        <p className="k-small k-muted" role="status" style={{ margin: 0, minHeight: 18 }}>
          {draft.state === 'saving' ? t('pb.saving') : draft.state === 'saved' ? t('pb.saved') : ''}
          {draft.state === 'error' && <><span style={{ color: NO.fg }}>{t('pb.saveErr')}</span> <button type="button" className="o2-link" onClick={() => void draft.flush()}>{t('pb.saveRetry')}</button></>}
        </p>
        <button type="button" className="k-btn2" disabled={!chosen.length} onClick={sendToAdvisor}>{t('pb.send')}</button>
        <Link className="k-link" to="/" state={askState} style={{ fontSize: 14 }}>{t('pb.ask')}</Link>
        <p className="k-guide" style={{ marginTop: 4 }}>{t('pb.notice')}</p>
      </div>
    </>
  );

  const bar = (
    <div className="p2-bar">
      <div className="tx">
        <strong className="p2-ml">{t('pl.mline', { h: hoursText(hours), c: coursesText(chosen.length) })}</strong>
      </div>
      <button type="button" className="k-btn" onClick={runCheck} disabled={!chosen.length || checking} style={{ padding: '0 14px' }}>{t('pl.checkShort')}</button>
    </div>
  );

  return (
    <Screen title={t('pb.title')} sub={t('pb.sub', { reg })} side={side} bar={bar}>
      {current.data && (
        <section className="k-card k-pad flex flex-col gap-2.5" aria-labelledby="pb-now">
          <h2 className="k-sec" id="pb-now">{t('pb.nowT')}</h2>
          <p className="k-small" style={{ margin: 0, color: '#353B49' }}>{t('pb.nowP')}</p>
          <div className="flex flex-wrap gap-2">
            {current.data.courses.map((c) => (
              <span key={c.code} className="k-src">
                <strong dir="ltr" style={{ fontWeight: 600 }}>{c.code}</strong>
                <span dir="auto">{c.name}</span>
                <button type="button" className="pb-now-x" disabled={savingNow} aria-label={t('pb.nowRemove', { name: c.name ?? c.code })} onClick={() => saveNow(nowCodes.filter((x) => x !== c.code))}>
                  <Glyph d="M6 6l12 12M18 6L6 18" size={12} stroke={2.2} />
                </button>
              </span>
            ))}
            {nowCodes.length < 10 && (
              <button type="button" className="pb-more" style={{ margin: 0 }} disabled={savingNow || !options.data} onClick={() => setPicking('now')}>
                <Glyph d="M12 5v14M5 12h14" size={14} stroke={2} />
                <span>{t('pb.nowAdd')}</span>
              </button>
            )}
          </div>
          {nowError && <p role="alert" className="k-small" style={{ color: NO.fg, margin: 0 }}>{t('pb.nowErr')}</p>}
        </section>
      )}
      <section className="pb-col" aria-labelledby="pb-term">
        <header className="pb-head">
          <h2 id="pb-term">{t('pb.term')}</h2>
          <span className="pb-hrs">{t('pl.mline', { h: hoursText(hours), c: coursesText(chosen.length) })}</span>
          <span className="sp" />
          {chosen.length > 0 && (
            <button type="button" className="pb-reset" onClick={() => update(Array(DEFAULT_SLOTS).fill(null))}>
              <Glyph d={SCREEN_ICONS.retry} size={14} stroke={2} />
              <span>{t('pb.reset')}</span>
            </button>
          )}
        </header>
        {!options.data && <div role="status" aria-label={t('common.loading')} className="k-pad"><span className="k-sk aa-skel" style={{ width: '50%', height: 14 }} /></div>}
        {options.data && (saved.data || saved.error != null) && (
          <ol className="pb-slots">
            {slots.map((code, i) => {
              const c = code ? byCode.get(code) : undefined;
              const flag = result?.courses.find((r) => r.code === code);
              return (
                <li key={i}>
                  {c ? (
                    <div className={`pb-card pb-${groupOf((flag ?? c).status) === 'cond' ? 'review' : groupOf((flag ?? c).status)}`}>
                      <button type="button" className="pb-x" aria-label={t('pl.remove', { name: c.name ?? c.code })} onClick={() => clear(i)}>
                        <Glyph d="M6 6l12 12M18 6L6 18" size={14} stroke={2.2} />
                      </button>
                      <strong dir="ltr">{c.code}</strong>
                      <span className="pb-nm" dir="auto">{c.name}</span>
                      <span className="pb-meta">
                        <StatusChip status={(flag ?? c).status} t={t} />
                        {c.credit_hours != null && <span>{hoursText(c.credit_hours)}</span>}
                      </span>
                      {whyText(t, flag ?? c) && <span className="k-small k-muted">{whyText(t, flag ?? c)}</span>}
                      {!!c.opens?.length && <span className="k-small k-muted">{opensText(t, fmtNumber, c.opens)}</span>}
                    </div>
                  ) : (
                    <button type="button" className="pb-empty" onClick={() => setPicking(i)} aria-label={t('pb.addTo', { n: fmtNumber(i + 1) })}>
                      <Glyph d="M12 5v14M5 12h14" size={22} stroke={1.6} />
                    </button>
                  )}
                </li>
              );
            })}
          </ol>
        )}
        {options.data && slots.length < max && (
          <button type="button" className="pb-more" onClick={() => update([...slots, null])}>
            <Glyph d="M12 5v14M5 12h14" size={14} stroke={2} />
            <span>{t('pb.addSlot')}</span>
          </button>
        )}
      </section>
      <p className="k-guide lg:hidden">{t('pb.notice')}</p>
      {picking !== null && options.data && (
        <CoursePicker
          courses={options.data.courses}
          taken={new Set(slots.filter((s): s is string => s !== null))}
          any={picking === 'now'}
          onPick={(code) => {
            if (picking === 'now') void saveNow([...nowCodes, code]);
            else put(picking, code);
            setPicking(null);
          }}
          onClose={() => setPicking(null)}
          t={t}
          fmtNumber={fmtNumber}
        />
      )}
    </Screen>
  );
}

function CheckResult({ result, t, fmtNumber }: { result: PlanCheckResult; t: Tr; fmtNumber: (n: number) => string }) {
  const g: Group = result.status === 'VALID' ? 'ok' : result.status === 'INVALID' ? 'no' : result.status === 'CONDITIONAL' ? 'cond' : 'review';
  const tone = TONE_OF[g];
  const problems = result.courses.filter((c) => c.status !== 'ELIGIBLE');
  const overLoad = result.reasons.includes('LOAD_LIMIT_EXCEEDED');
  const { total_credit_hours: total, max_credit_hours: maxH } = result.load;
  const changes = [
    ...(overLoad && total != null && maxH != null && total > maxH ? [t('pb.changeHours', { n: fmtNumber(total - maxH) })] : []),
    ...result.courses.filter((c) => groupOf(c.status) === 'no' && c.missing.length).map((c) => t(c.missing.every((code) => c.with_same_term?.includes(code)) ? 'pb.changeAdd' : 'pb.changePass', { codes: c.missing.join(', '), code: c.code })),
  ];
  return (
    <div className="pb-res" role="status" style={{ color: tone.fg, background: tone.bg, borderColor: tone.line }}>
      <strong>{t(`pb.res.${g}` as 'pb.res.ok')}</strong>
      <span className="k-small">
        {maxH != null ? t('pb.loadMax', { n: fmtNumber(total ?? 0), m: fmtNumber(maxH) }) : t('pb.loadUnknown', { n: fmtNumber(total ?? 0) })}
      </span>
      {overLoad && <span className="k-small">{t('pb.overload')}</span>}
      {problems.length > 0 && (
        <ul>
          {problems.map((c) => (
            <li key={c.code}>
              <span dir="ltr" style={{ fontWeight: 600 }}>{c.code}</span> · {t(`pb.st.${groupOf(c.status)}` as 'pb.st.ok')}
              {whyText(t, c) && <> · {whyText(t, c)}</>}
            </li>
          ))}
        </ul>
      )}
      {changes.length > 0 && (
        <>
          <strong className="k-small">{t('pb.changeT')}</strong>
          <ul>{changes.map((line) => <li key={line}>{line}</li>)}</ul>
        </>
      )}
    </div>
  );
}

function CoursePicker({
  courses,
  taken,
  any = false,
  onPick,
  onClose,
  t,
  fmtNumber,
}: {
  courses: PlanCourse[];
  taken: Set<string>;
  /** Picking what the student already takes: the SIS allowed it, so nothing is blocked. */
  any?: boolean;
  onPick: (code: string) => void;
  onClose: () => void;
  t: Tr;
  fmtNumber: (n: number) => string;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState('');
  useEffect(() => {
    const d = ref.current;
    if (d && !d.open) d.showModal();
  }, []);
  const q = query.trim().toLowerCase();
  const shown = courses.filter((c) => !q || c.code.toLowerCase().includes(q) || (c.name ?? '').toLowerCase().includes(q));
  const groups: Group[] = ['ok', 'cond', 'review', 'no'];

  return (
    <dialog ref={ref} className="pb-dlg" aria-labelledby="pb-dlg-t" onClose={onClose} onClick={(e) => e.target === ref.current && ref.current?.close()}>
      <div className="pb-dlg-in">
        <header>
          <h2 id="pb-dlg-t">{t('pb.pickT')}</h2>
          <button type="button" className="pb-x" aria-label={t('pb.close')} onClick={() => ref.current?.close()}>
            <Glyph d="M6 6l12 12M18 6L6 18" size={16} stroke={2} />
          </button>
        </header>
        <label className="k-field">
          <span className="sr-only">{t('pb.search')}</span>
          <input className="k-input w-full" type="search" autoFocus value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t('pb.searchPh')} />
        </label>
        <div className="pb-list">
          {groups.map((g) => {
            const list = shown.filter((c) => groupOf(c.status) === g);
            if (!list.length) return null;
            return (
              <section key={g} aria-label={t(`pb.g.${g}` as 'pb.g.ok')}>
                <h3>{t(`pb.g.${g}` as 'pb.g.ok')} <span className="k-muted">{fmtNumber(list.length)}</span></h3>
                {list.map((c) => {
                  const inPlan = taken.has(c.code);
                  const disabled = inPlan || (!any && blockedInPicker(c, taken));
                  return (
                    <button key={c.code} type="button" className="pb-opt" disabled={disabled} onClick={() => onPick(c.code)}>
                      <span className="pb-opt-main">
                        <strong dir="ltr">{c.code}</strong>
                        <span dir="auto">{c.name}</span>
                        {!any && !!c.opens?.length && <small>{opensText(t, fmtNumber, c.opens)}</small>}
                      </span>
                      <span className="pb-opt-side">
                        {inPlan ? t('pb.inPlan') : (g === 'no' || g === 'cond') && whyText(t, c) ? whyText(t, c) : c.credit_hours != null ? hoursLabel(t, fmtNumber, c.credit_hours) : ''}
                      </span>
                    </button>
                  );
                })}
              </section>
            );
          })}
          {!shown.length && <p className="k-muted k-small">{t('pb.noMatch')}</p>}
        </div>
      </div>
    </dialog>
  );
}
