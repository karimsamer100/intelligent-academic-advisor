import { useEffect, useRef, useState } from 'react';
import type { AnswerReceipt, CasePlan, SourceText } from '../api';
import { getSourceText } from '../data';
import { useI18n, type Locale } from '../i18n/I18nProvider';
import { sourceName, uniqueCitations, type CitationRef } from '../lib/answer';
import { loadLines } from '../lib/planHours';
import { SCREEN_ICONS } from './screen';
import { Glyph } from './shell';

type Source = ReturnType<typeof uniqueCitations>[number];

function sourceLabel(c: Pick<Source, 'source_id' | 'page'>, locale: Locale, page: (p: string | number) => string): string {
  return `${sourceName(c.source_id, locale)}${c.page != null ? `${locale === 'ar' ? '، ' : ', '}${page(c.page)}` : ''}`;
}

/** Source names that open the stored original text. */
export function SourceButtons({ citations, locale }: { citations: CitationRef[]; locale?: Locale }) {
  const { tIn, locale: ui } = useI18n();
  const ml = locale ?? ui;
  const [open, setOpen] = useState<Source | null>(null);
  const list = uniqueCitations(citations);
  if (!list.length) return null;
  return (
    <>
      <div className="flex flex-wrap gap-2">
        {list.map((c) => (
          <button key={`${c.source_id}-${c.page}`} type="button" className="k-src ev-src" onClick={() => setOpen(c)}>
            <Glyph d={SCREEN_ICONS.doc} size={13} stroke={2} />
            <span>{sourceLabel(c, ml, (page) => tIn(ml, 'chat.page', { page }))}</span>
          </button>
        ))}
      </div>
      {open && <SourceDialog source={open} locale={ml} onClose={() => setOpen(null)} />}
    </>
  );
}

function SourceDialog({ source, locale, onClose }: { source: Source; locale: Locale; onClose: () => void }) {
  const { tIn } = useI18n();
  const ref = useRef<HTMLDialogElement>(null);
  const [texts, setTexts] = useState<SourceText[] | null>(null);
  /** How many of the texts could not be read. */
  const [failed, setFailed] = useState(0);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    const d = ref.current;
    if (d && !d.open) d.showModal();
  }, []);
  useEffect(() => {
    let alive = true;
    setFailed(0);
    setTexts(null);
    void Promise.allSettled(source.refs.map((r) => getSourceText({ source_id: source.source_id, page: source.page, ...r }))).then((results) => {
      if (!alive) return;
      const found = results.flatMap((r) => (r.status === 'fulfilled' ? [r.value] : []));
      setFailed(results.length - found.length);
      // Two rules can quote the same line of the bylaw: show it once.
      setTexts(found.filter((f, i) => f.text && found.findIndex((x) => x.text === f.text && x.course_code === f.course_code) === i));
    });
    return () => {
      alive = false;
    };
  }, [source, tick]);

  const title = sourceLabel(source, locale, (page) => tIn(locale, 'chat.page', { page }));
  return (
    <dialog ref={ref} className="pb-dlg" dir={locale === 'ar' ? 'rtl' : 'ltr'} lang={locale} aria-labelledby="ev-t" onClose={onClose} onClick={(e) => e.target === ref.current && ref.current?.close()}>
      <div className="pb-dlg-in">
        <header>
          <h2 id="ev-t">{title}</h2>
          <button type="button" className="pb-x" aria-label={tIn(locale, 'pb.close')} onClick={() => ref.current?.close()}>
            <Glyph d="M6 6l12 12M18 6L6 18" size={16} stroke={2} />
          </button>
        </header>
        <div className="pb-list">
          {!texts && <span role="status" aria-label={tIn(locale, 'common.loading')} className="k-sk aa-skel" style={{ width: '70%', height: 14 }} />}
          {failed > 0 && (
            <div role="alert" className="flex flex-col items-start gap-2.5">
              <p className="m-0">{tIn(locale, texts?.length ? 'src.failedSome' : 'src.failed')}</p>
              <button type="button" className="k-btn2" onClick={() => setTick((n) => n + 1)}>{tIn(locale, 'common.retry')}</button>
            </div>
          )}
          {texts?.length === 0 && failed === 0 && <p className="m-0">{tIn(locale, 'src.none')}</p>}
          {texts?.map((s, i) => (
            <figure key={i} className="ev-q">
              {s.course_code && <p className="k-lab">{tIn(locale, 'src.prereq', { code: s.course_code })}</p>}
              {s.is_summary && <p className="k-lab">{tIn(locale, 'src.summary')}</p>}
              <blockquote dir="auto">{s.text}</blockquote>
              {s.title && <figcaption dir="ltr">{s.title}</figcaption>}
            </figure>
          ))}
          {!!texts?.length && <p className="k-guide m-0">{tIn(locale, texts.some((s) => s.is_summary) ? 'src.noteSummary' : texts.every((s) => s.kind === 'DOCUMENT') ? 'src.note' : 'src.noteRule')}</p>}
        </div>
      </div>
    </dialog>
  );
}

/** What an answer was based on, fixed when it was given. */
export function Receipt({ receipt, locale }: { receipt: AnswerReceipt | null | undefined; locale?: Locale }) {
  const { tIn, locale: ui, fmtDate } = useI18n();
  if (!receipt) return null;
  const ml = locale ?? ui;
  const parts = [
    tIn(ml, 'rc.answered', { date: fmtDate(receipt.answered_at) }),
    receipt.record_date ? tIn(ml, 'rc.record', { date: fmtDate(receipt.record_date) }) : null,
    receipt.data_version ? tIn(ml, 'rc.data', { v: receipt.data_version }) : null,
  ].filter(Boolean);
  return <p className="ev-rc">{parts.join(' · ')}</p>;
}

/** The plan a student attached, with the server's own check of it. */
export function AttachedPlan({ plan }: { plan: CasePlan }) {
  const { t, fmtNumber, fmtDate } = useI18n();
  const group = (s: string) => (s === 'ELIGIBLE' ? 'ok' : s === 'CONDITIONAL' ? 'cond' : s === 'NOT_ELIGIBLE' ? 'no' : 'review');
  const overall = plan.status === 'VALID' ? 'ok' : plan.status === 'INVALID' ? 'no' : plan.status === 'CONDITIONAL' ? 'cond' : 'review';
  return (
    <div className="flex flex-col gap-2">
      <p className="k-lab">{t('cp.title')}</p>
      <p className="m-0" style={{ fontSize: 14.5, fontWeight: 600 }}>{t(`pb.res.${overall}` as 'pb.res.ok')}</p>
      <ul className="ev-plan">
        {plan.courses.map((c) => {
          const g = group(c.status);
          const why = c.if_passed?.length ? t('pb.ifPassed', { codes: c.if_passed.join(', ') }) : c.missing.length ? t('pb.needs', { codes: c.missing.join(', ') }) : '';
          return (
            <li key={c.code}>
              <strong dir="ltr">{c.code}</strong>
              <span dir="auto" className="nm">{c.name}</span>
              <span className="k-muted k-small">{why || t(`pb.st.${g}` as 'pb.st.ok')}</span>
            </li>
          );
        })}
      </ul>
      <p className="k-muted k-small m-0">
        {loadLines(t, fmtNumber, { total: plan.total_credit_hours, maxHours: plan.max_credit_hours, maxCourses: plan.max_course_count, overLimit: plan.max_course_count ? plan.courses.length > plan.max_course_count : overall === 'no' }).join(' ')}{' · '}
        {t('cp.checked', { date: fmtDate(plan.checked_at) })}
      </p>
    </div>
  );
}
