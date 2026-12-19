import type { FieldTrainingProgress } from '../api';
import type { MessageKey } from '../i18n/en';
import { num } from './format';

type T = (key: MessageKey, vars?: Record<string, string | number>) => string;

/** One plain sentence about field training, from the profile data only. */
export function trainingCaption(
  t: T,
  fmtNumber: (v: number) => string,
  training: FieldTrainingProgress | undefined,
  earnedCredits: number | null,
): string {
  if (training?.status === 'LOCKED' && training.opens_at_credits !== null)
    return t('progress.trainingLocked', {
      n: fmtNumber(training.opens_at_credits),
      away: num(earnedCredits === null ? null : Math.max(0, training.opens_at_credits - earnedCredits), fmtNumber),
    });
  if (training?.status === 'OPEN') return t('progress.trainingOpen');
  if (training?.status === 'IN_PROGRESS')
    return t('progress.trainingProgress', { done: num(training.weeks_completed, fmtNumber), total: num(training.weeks_required, fmtNumber) });
  if (training?.status === 'DONE') return t('progress.trainingDone');
  // The SIS paste gives approved weeks even when no status is known.
  if (training && training.weeks_completed !== null && training.weeks_required !== null)
    return t('progress.trainingProgress', { done: fmtNumber(training.weeks_completed), total: fmtNumber(training.weeks_required) });
  return t('common.unavailable');
}
