/**
 * A plan change that the server has not confirmed yet, so a refresh right after a
 * pick does not lose it. Stored with its owner and cleared once saved or on sign-out.
 */
const KEY = 'aa.planDraft.v1';

export interface PendingPlan {
  codes: string[];
  /** The saved plan the change started from. */
  base: string[];
}

export function readPendingPlan(owner: string | undefined): PendingPlan | null {
  if (!owner) return null;
  try {
    const saved = JSON.parse(window.sessionStorage.getItem(KEY) ?? 'null') as (PendingPlan & { owner?: string }) | null;
    return saved?.owner === owner && Array.isArray(saved.codes) && Array.isArray(saved.base) ? { codes: saved.codes, base: saved.base } : null;
  } catch {
    return null;
  }
}

export function writePendingPlan(owner: string | undefined, plan: PendingPlan): void {
  if (!owner) return;
  try {
    window.sessionStorage.setItem(KEY, JSON.stringify({ owner, ...plan }));
  } catch {
    /* storage unavailable: the page still saves it as usual */
  }
}

export function clearPendingPlan(): void {
  try {
    window.sessionStorage.removeItem(KEY);
  } catch {
    /* storage unavailable: nothing was saved */
  }
}

/** Same courses, in any order. */
export function samePlan(a: string[], b: string[]): boolean {
  return a.length === b.length && [...a].sort().join() === [...b].sort().join();
}
