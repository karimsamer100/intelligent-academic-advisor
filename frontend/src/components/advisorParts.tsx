import { useMemo } from 'react';
import { Link } from 'react-router-dom';
import type { CaseStudentSnapshot, ReviewCase } from '../api';
import { useAdvisorRisk, type RiskLevel } from '../data';
import { useI18n } from '../i18n/I18nProvider';
import { levelLabel, num, regulationYear } from '../lib/format';
import { SCREEN_ICONS } from './screen';
import { Glyph, initialsOf } from './shell';

export const TONE = {
  ok: { fg: '#18663F', bg: '#E7F2EC', line: '#B5D6C3', icon: '#1E7A4C' },
  no: { fg: '#A62D24', bg: '#FBEDEB', line: '#E9BDB7', icon: '#C0362C' },
  review: { fg: '#7F4A00', bg: '#FBF1E1', line: '#E7CB9D', icon: '#A86200' },
  neutral: { fg: '#353B49', bg: '#ECEEF3', line: '#D2D7E3', icon: '#5A657D' },
};

export function useRisk(students?: CaseStudentSnapshot[]) {
  const { locale } = useI18n();
  return useAdvisorRisk(locale, students);
}

const RISK: Record<RiskLevel, { key: 'aq.high' | 'aq.watch' | 'aq.none'; fg: string; icon: string; d: string }> = {
  high: { key: 'aq.high', fg: '#A62D24', icon: '#C0362C', d: SCREEN_ICONS.warn },
  medium: { key: 'aq.watch', fg: '#7F4A00', icon: '#A86200', d: SCREEN_ICONS.flag },
  low: { key: 'aq.none', fg: '#5A657D', icon: '#5A657D', d: SCREEN_ICONS.check },
};

/** Risk label with icon. A dash when the standing is unknown. */
export function RiskBadge({ studentId, showWhy = false, risks }: { studentId: string; showWhy?: boolean; risks: Record<string, { level: RiskLevel; reason: string }> | undefined }) {
  const { t } = useI18n();
  const r = risks?.[studentId];
  if (!r) return <span className="k-muted">{t('aq.noRisk')}</span>;
  const x = RISK[r.level];
  return (
    <>
      <span className="q-risk" style={{ color: x.fg }}>
        <span style={{ display: 'inline-flex', color: x.icon }}><Glyph d={x.d} size={14} stroke={2} /></span>
        <span>{t(x.key)}</span>
      </span>
      {showWhy && r.reason && <span className="k-muted k-small" style={{ display: 'block' }}>{r.reason}</span>}
    </>
  );
}

export function levelText(level: string | null, locale: 'en' | 'ar', t: (k: 'as.level', v: { l: string }) => string): string {
  return level ? t('as.level', { l: levelLabel(level, locale) }) : '—';
}

/** Student record side card, shared by the case view and the student page. */
export function RecordAside({ student: s, footer, currentTermNote = false }: { student: CaseStudentSnapshot; footer?: React.ReactNode; currentTermNote?: boolean }) {
  const { t, locale, fmtNumber } = useI18n();
  const students = useMemo(() => [s], [s]);
  const risk = useRisk(students);
  const kv: Array<{ l: string; v: string; w: string }> = [
    { l: t('av.gpa'), v: num(s.gpa, (v) => fmtNumber(v, 2)), w: '' },
    { l: t('av.hrs'), v: num(s.credits_completed, fmtNumber), w: s.credits_required !== null ? t('av.hrsOf', { total: fmtNumber(s.credits_required) }) : '' },
    ...(currentTermNote ? [{ l: t('av.cur'), v: '—', w: t('av.curW') }] : []),
  ];
  return (
    <aside className="k-card" aria-label={t('av.recT')}>
      <div className="v-sec">
        <div className="v-head">
          <span className="k-av" style={{ width: 44, height: 44 }} aria-hidden="true">{initialsOf(s.display_name)}</span>
          <div>
            <strong>{s.display_name}</strong>
            <span className="k-muted k-small" dir="ltr">{s.university_id}</span>
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <span className="k-reg">{t('nav.regShort', { reg: regulationYear(s.regulation) })}</span>
          {s.level && <span className="k-reg">{levelText(s.level, locale, t)}</span>}
        </div>
        {risk.data?.[s.student_id] && <div><RiskBadge studentId={s.student_id} risks={risk.data} showWhy /></div>}
      </div>
      <div className="v-sec">
        <div className="v-kv">
          {kv.map((k) => (
            <div key={k.l}>
              <span className="k-lab">{k.l}</span>
              <strong>{k.v}</strong>
              {k.w && <span className="k-why">{k.w}</span>}
            </div>
          ))}
        </div>
      </div>
      {footer && <div className="v-sec">{footer}</div>}
    </aside>
  );
}

export function RecordLink({ studentId }: { studentId: string }) {
  const { t } = useI18n();
  return (
    <Link className="k-link" to={`/advisor/students/${studentId}`} style={{ fontSize: 14 }}>
      {t('av.fullRec')}
    </Link>
  );
}

export function caseWhy(c: ReviewCase, fallback: string): string {
  return c.review_reasons[0] ?? fallback;
}
