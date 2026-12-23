import { useEffect, useId, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { isApiError, type ImportIssue, type ImportPreview } from '../api';
import { useAuth } from '../auth/AuthProvider';
import { SCREEN_ICONS, Screen } from '../components/screen';
import { Glyph } from '../components/shell';
import { useStudentData } from '../components/StudentLayout';
import { confirmImport, previewImport, useImportIdentityCheck } from '../data';
import { useI18n } from '../i18n/I18nProvider';
import { programName, regulationYear } from '../lib/format';

type Problem = { kind: 'unreadable' | 'other' | 'program' | 'big' | 'generic' };

function ProblemBox({ title, text }: { title: string; text: string }) {
  return (
    <div id="i-err" role="alert" className="i-match" style={{ color: '#A62D24', background: '#FBEDEB', borderColor: '#E9BDB7' }}>
      <span style={{ display: 'inline-flex', color: '#C0362C', marginTop: 2 }}><Glyph d={SCREEN_ICONS.warn} size={16} stroke={2} /></span>
      <span>
        <strong style={{ fontWeight: 600, display: 'block' }}>{title}</strong>
        <span style={{ color: '#353B49' }}>{text}</span>
      </span>
    </div>
  );
}

// SIS record import: preview, then confirm with the same pasted text.
export function ImportPage() {
  const { t, locale, fmtNumber } = useI18n();
  const { refresh } = useAuth();
  const { summary, extras, reloadRecord } = useStudentData();
  const identity = useImportIdentityCheck();
  const navigate = useNavigate();
  const fieldId = useId();
  const [text, setText] = useState('');
  // The exact text behind the preview on screen: this, and nothing newer, is what gets saved.
  const [checked, setChecked] = useState<{ text: string; preview: ImportPreview } | null>(null);
  const preview = checked?.preview ?? null;
  const [problem, setProblem] = useState<Problem | null>(null);
  const [busy, setBusy] = useState<'check' | 'save' | null>(null);
  /** The student agreed that the courses missing from this text leave the record. */
  const [accepted, setAccepted] = useState(false);
  const missing = preview?.missing_courses ?? [];
  const open = useRef(true);
  useEffect(() => {
    open.current = true;
    return () => {
      open.current = false;
    };
  }, []);

  const check = async (sent = text) => {
    setBusy('check');
    setProblem(null);
    setAccepted(false);
    try {
      const found = await previewImport(sent);
      setChecked({ text: sent, preview: found });
    } catch (err) {
      const code = isApiError(err) ? String(err.code) : '';
      if (code === 'SIS_IDENTITY_MISMATCH') setProblem({ kind: 'other' });
      else if (code === 'SIS_PROGRAM_UNSUPPORTED') setProblem({ kind: 'program' });
      else if (code === 'PAYLOAD_TOO_LARGE') setProblem({ kind: 'big' });
      else if (code === 'SIS_PASTE_INVALID' || code === 'IMPORT_NOTHING_FOUND') setProblem({ kind: 'unreadable' });
      else setProblem({ kind: 'generic' });
    } finally {
      setBusy(null);
    }
  };

  const save = async () => {
    if (!checked) return;
    setBusy('save');
    try {
      await confirmImport(checked.text, missing.length > 0 && accepted);
      refresh();
      reloadRecord();
      // The student may have gone to another page while it was saving.
      if (open.current) navigate('/', { replace: true, state: { fresh: Date.now() } });
    } catch (err) {
      // The record grew since this text was checked: check again to list what would go.
      if (isApiError(err) && err.code === 'RECORD_WOULD_LOSE_COURSES') return void check(checked.text);
      setProblem({ kind: 'generic' });
      setBusy(null);
    }
  };

  const step = preview ? 2 : 1;
  const steps = [t('imp.s1'), t('imp.s2'), t('imp.s3')];
  const sideBlock = (
    <>
      <h2 className="k-sec">{t('imp.privT')}</h2>
      <p className="k-small" style={{ margin: 0, color: '#353B49' }}>{t('imp.privP')}</p>
      <div className="flex flex-col gap-2">
        <p className="k-lab">{t('imp.keepT')}</p>
        <ul className="i-keep">
          {[0, 1, 2, 3].map((i) => (
            <li key={i}>
              <span style={{ color: '#1E7A4C', display: 'inline-flex', marginTop: 3 }}><Glyph d={SCREEN_ICONS.check} size={14} stroke={2} /></span>
              <span>{t(`imp.keep${i}` as 'imp.keep0')}</span>
            </li>
          ))}
        </ul>
      </div>
      <div className="flex flex-col gap-2">
        <p className="k-lab">{t('imp.dropT')}</p>
        <ul className="i-keep">
          {[0, 1, 2, 3, 4].map((i) => (
            <li key={i}>
              <span style={{ color: '#5A657D', display: 'inline-flex', marginTop: 3 }}><Glyph d={SCREEN_ICONS.x} size={14} stroke={2} /></span>
              <span>{t(`imp.drop${i}` as 'imp.drop0')}</span>
            </li>
          ))}
        </ul>
      </div>
    </>
  );

  const rows = preview?.rows ?? [];
  const courses = new Set(rows.map((r) => r.code)).size;
  const byTerm = new Map<string, number>();
  rows.forEach((r) => byTerm.set(r.term ?? '—', (byTerm.get(r.term ?? '—') ?? 0) + 1));
  const matchLine =
    identity.data?.matches && extras?.university_id
      ? `${t('imp.match', { id: extras.university_id })} ${t('nav.regShort', { reg: regulationYear(summary?.regulation) })}, ${programName(summary?.program ?? null, locale)}.`
      : null;

  return (
    <Screen title={t('imp.title')} sub={t('imp.sub')} side={sideBlock}>
      <ol className="i-steps" aria-label={t('imp.stepsLabel')}>
        {steps.map((label, i) => (
          <li key={label} className={i + 1 < step ? 'done' : i + 1 === step ? 'on' : ''} aria-current={i + 1 === step ? 'step' : undefined}>
            <b>{i + 1 < step ? <Glyph d="M5 12.5l4.5 4.5L19 7.5" size={14} stroke={2.4} /> : i + 1}</b>
            <span>{label}</span>
            {i < 2 && <i aria-hidden="true" />}
          </li>
        ))}
      </ol>

      {!preview ? (
        <section className="k-card k-pad flex flex-col gap-4">
          <h2 className="k-sec">{t('imp.howT')}</h2>
          <ol className="i-how">
            {[0, 1, 2, 3].map((i) => (
              <li key={i}>{t(`imp.how${i}` as 'imp.how0')}</li>
            ))}
          </ol>
          <div className="k-field">
            <label htmlFor={fieldId}>{t('imp.taLabel')}</label>
            <small id={`${fieldId}-h`}>{t('imp.taHint')}</small>
            <textarea
              id={fieldId}
              dir="ltr"
              className="k-ta i-ta text-start"
              value={text}
              readOnly={busy !== null}
              onChange={(e) => setText(e.target.value)}
              placeholder={t('imp.taPh')}
              aria-describedby={problem ? `${fieldId}-h i-err` : `${fieldId}-h`}
              aria-invalid={problem ? true : undefined}
              style={problem ? { borderColor: '#C0362C' } : undefined}
            />
          </div>
          {problem?.kind === 'unreadable' && <ProblemBox title={t('imp.unT')} text={t('imp.unP')} />}
          {problem?.kind === 'other' && <ProblemBox title={t('imp.otT')} text={t('imp.otP')} />}
          {problem?.kind === 'program' && <ProblemBox title={t('imp.progUnT')} text={t('imp.progUnP')} />}
          {problem?.kind === 'big' && <ProblemBox title={t('imp.bigT')} text={t('imp.bigP')} />}
          {problem?.kind === 'generic' && <ProblemBox title={t('err.generic')} text={t('imp.guide')} />}
          <div className="flex flex-wrap gap-2.5">
            <button type="button" className="k-btn" onClick={() => void check()} disabled={!text.trim() || busy !== null}>
              {busy === 'check' ? t('import.checking') : t('imp.read')}
            </button>
            {(problem || text) && (
              <button type="button" className="k-btn2" onClick={() => { setText(''); setProblem(null); }}>{t('imp.clear')}</button>
            )}
          </div>
        </section>
      ) : (
        <section className="k-card" aria-labelledby="i-pv">
          <div className="k-ch">
            <h2 id="i-pv">{t('imp.pvT')}</h2>
            <span className="sp" />
            <small>{t('imp.pvHint')}</small>
          </div>
          <div className="k-pad flex flex-col gap-3.5">
            {matchLine && (
              <div className="i-match" style={{ color: '#18663F', background: '#E7F2EC', borderColor: '#B5D6C3' }}>
                <span style={{ display: 'inline-flex', color: '#1E7A4C', marginTop: 2 }}><Glyph d={SCREEN_ICONS.check} size={16} stroke={2} /></span>
                <span>{matchLine}</span>
              </div>
            )}
            <div className="k-facts grid-cols-2" style={{ border: '1px solid #E3E6EE', borderRadius: 12 }}>
              <div className="k-fact" style={{ borderInlineStartWidth: 0 }}><p className="k-lab">{t('imp.fTerms')}</p><strong className="k-n2">{fmtNumber(preview.terms_found)}</strong></div>
              <div className="k-fact"><p className="k-lab">{t('imp.fCourses')}</p><strong className="k-n2">{fmtNumber(courses)}</strong></div>
            </div>
            {missing.length > 0 && (
              <div className="flex flex-col gap-2.5 rounded-xl border p-3.5" style={{ background: '#FBF1E1', borderColor: '#E7CB9D' }}>
                <strong style={{ color: '#7F4A00' }}>{t('imp.loseT', { n: fmtNumber(missing.length) })}</strong>
                <p className="k-small m-0">{t('imp.loseP')}</p>
                <ul className="m-0 flex list-none flex-wrap gap-2 p-0">
                  {missing.map((c) => (
                    <li key={c.code} className="k-src"><strong dir="ltr">{c.code}</strong> {c.name && <span dir="auto">{c.name}</span>}</li>
                  ))}
                </ul>
                <label className="ev-check">
                  <input type="checkbox" checked={accepted} onChange={(e) => setAccepted(e.target.checked)} />
                  <span>{t('imp.loseOk')}</span>
                </label>
              </div>
            )}
            {preview.issues_count > 0 && (
              <div className="flex flex-col gap-2">
                <p className="k-why" style={{ color: '#7F4A00' }}>{t('import.issues', { n: fmtNumber(preview.issues_count) })}</p>
                <ul className="i-terms" style={{ border: '1px solid #E7CB9D', borderRadius: 12 }}>
                  {rows.filter((r) => r.issue && r.issue !== 'MISSING_GRADE').map((r) => (
                    <li key={`${r.line}-${r.code}`} style={{ display: 'block' }}>
                      <strong dir="ltr" style={{ fontWeight: 600 }}>{r.code}</strong>
                      {r.name && <span dir="auto"> {r.name}</span>}
                      <span className="k-small" style={{ display: 'block', color: '#353B49' }}>{t(`imp.is.${r.issue as Exclude<ImportIssue, 'MISSING_GRADE'>}`)}</span>
                    </li>
                  ))}
                </ul>
                <p className="k-small" style={{ margin: 0, color: '#353B49' }}>
                  {t(preview.history_coverage === 'PARTIAL' ? 'imp.effectAll' : 'imp.effectRow')}
                </p>
              </div>
            )}
            {preview.credits_check && !preview.credits_check.matches && (
              <p className="k-small" style={{ margin: 0, color: '#7F4A00' }}>
                {t('imp.hoursDiff', { sis: fmtNumber(preview.credits_check.sis_hours), n: fmtNumber(preview.credits_check.counted_hours) })}
              </p>
            )}
            <p className="k-small" style={{ margin: 0, color: '#353B49' }}>{t('imp.unverified')}</p>
          </div>
          <ul className="i-terms" style={{ borderTop: '1px solid #E3E6EE' }}>
            {[...byTerm].map(([term, n]) => (
              <li key={term}>
                <span>{term}</span>
                <span className="k-muted">{t('imp.terms', { n: fmtNumber(n) })}</span>
              </li>
            ))}
          </ul>
          <div className="k-pad flex flex-col gap-2.5" style={{ borderTop: '1px solid #E3E6EE' }}>
            <p className="k-lab">{t('imp.removedT')}</p>
            <div className="flex flex-wrap gap-2">
              {[0, 1, 2, 3].map((i) => (
                <span key={i} className="k-src">
                  <Glyph d={SCREEN_ICONS.lock} size={13} stroke={2} />
                  <span>{t(`imp.removed${i}` as 'imp.removed0')}</span>
                </span>
              ))}
            </div>
          </div>
          {problem && <div className="k-pad"><ProblemBox title={t('err.generic')} text={t('imp.guide')} /></div>}
          <div className="flex flex-wrap gap-2.5" style={{ padding: '16px 20px', borderTop: '1px solid #E3E6EE' }}>
            <button type="button" className="k-btn" onClick={save} disabled={busy !== null || (missing.length > 0 && !accepted)}>{busy === 'save' ? t('import.saving') : t('imp.save')}</button>
            <button type="button" className="k-btn2" onClick={() => { setChecked(null); setProblem(null); }} disabled={busy !== null}>{t('imp.pasteAgain')}</button>
          </div>
        </section>
      )}
      <p className="k-guide">{t('imp.guide')}</p>
    </Screen>
  );
}
