import { Link } from 'react-router-dom';
import { isApiError } from '../api';
import { useDegreeRequirements } from '../data';
import { useI18n } from '../i18n/I18nProvider';
import { num } from '../lib/format';
import { EmptyCard, SCREEN_ICONS } from './screen';
import { useStudentData } from './StudentLayout';

/** The server knows no record for this account yet: a new student, not a failure. */
export function hasNoRecord(error: unknown): boolean {
  return isApiError(error) && error.status === 404;
}

export function ImportCard() {
  const { t } = useI18n();
  return <EmptyCard glyph={SCREEN_ICONS.download} title={t('dp.emptyT')} text={t('rec.emptyP')} cta={t('dp.emptyCta')} to="/import" />;
}

/** Without this a profile that failed to load looks like a student with no GPA. */
export function ProfileErrorNote() {
  const { t } = useI18n();
  const { extras, extrasError, reloadExtras, summary } = useStudentData();
  if (extras || !extrasError || !summary || hasNoRecord(extrasError)) return null;
  return (
    <p className="i-match m-0" role="alert" style={{ color: '#7F4A00', background: '#FBF1E1', borderColor: '#E7CB9D' }}>
      <span>{t('rec.profileT')}</span> <button type="button" className="k-link" onClick={reloadExtras}>{t('common.retry')}</button>
    </p>
  );
}

/** Shown where the record is used while some of its rows could not be read. */
export function PartialRecordNote() {
  const { t } = useI18n();
  const { extras } = useStudentData();
  if (extras?.history_coverage !== 'PARTIAL') return null;
  return (
    <p className="i-match m-0" role="status" style={{ color: '#7F4A00', background: '#FBF1E1', borderColor: '#E7CB9D' }}>
      <span>{t('rec.partial')} <Link className="k-link" to="/import">{t('rec.again')}</Link></span>
    </p>
  );
}

/** The hours SIS shows next to the ones counted here, when they differ. */
export function HoursDifference() {
  const { t, fmtNumber } = useI18n();
  const check = useStudentData().extras?.credits_check;
  if (!check || check.matches) return null;
  return (
    <p className="k-small" style={{ margin: 0, color: '#7F4A00' }}>
      {t('imp.hoursDiff', { sis: fmtNumber(check.sis_hours), n: fmtNumber(check.counted_hours) })}
    </p>
  );
}

/** Earned hours above what the degree can count, e.g. extra electives. Null when all of them count. */
export function useCountedHours(): { counted: number | null; note: string | null } {
  const { t, fmtNumber } = useI18n();
  const credits = useStudentData().summary?.credits;
  if (!credits || credits.required === null || credits.completed === null) return { counted: credits?.completed ?? null, note: null };
  const counted = credits.remaining === null ? credits.completed : Math.min(credits.completed, credits.required - credits.remaining);
  const note = counted < credits.completed ? t('home.counted', { c: fmtNumber(counted), n: fmtNumber(credits.completed), total: fmtNumber(credits.required) }) : null;
  return { counted, note };
}

/** With no hours left there can still be electives, training or a part to confirm. */
export function HoursDoneNote() {
  const remaining = useStudentData().summary?.credits.remaining;
  return remaining === 0 ? <HoursDone /> : null;
}

function HoursDone() {
  const { t, locale, fmtNumber } = useI18n();
  const { extras } = useStudentData();
  const req = useDegreeRequirements(locale);
  if (req.loading) return null;
  const training = extras?.field_training;
  const weeks = { done: training?.weeks_completed ?? null, total: training?.weeks_required ?? null };
  const open = [
    ...(req.data?.groups ?? []).filter((g) => g.required !== null && g.earned < g.required).map((g) => g.name),
    ...(weeks.total !== null && (weeks.done ?? 0) < weeks.total ? [`${t('dp.ftT')} (${t('dp.ftOf', { done: num(weeks.done, fmtNumber), total: fmtNumber(weeks.total) })})`] : []),
  ];
  const text = open.length
    ? t('home.doneOpen', { list: open.join(locale === 'ar' ? '، ' : ', ') })
    : !req.data || weeks.total === null || req.data.needsReview
      ? t('home.doneUnsure')
      : t('home.doneAll');
  return <p className="i-match m-0" role="status">{text}</p>;
}
