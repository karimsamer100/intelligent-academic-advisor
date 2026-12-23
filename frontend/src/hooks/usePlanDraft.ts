import { useCallback, useEffect, useRef, useState } from 'react';
import { getToken, isApiError, SIGNING_OUT_EVENT } from '../api';
import { getSavedPlan, savePlan } from '../data';
import { clearPendingPlan, readPendingPlan, samePlan, writePendingPlan } from '../lib/planDraft';

/** `conflict`: another device saved a different plan since this page read it. */
export type PlanSaveState = 'idle' | 'saving' | 'saved' | 'error' | 'conflict';

const SAVE_AFTER_MS = 500;

/**
 * Saves the plan shortly after each change, one save at a time, newest last. Every
 * save names the plan it started from, so it never replaces one it has not seen.
 */
export function usePlanDraft(owner: string | undefined) {
  const [state, setState] = useState<PlanSaveState>('idle');
  /** Every save goes out as the student who made it, even if someone else signs in meanwhile. */
  const [token] = useState(getToken);
  const base = useRef<string[]>([]);
  /** The plan still to save, and the one on its way. */
  const waiting = useRef<string[] | null>(null);
  const sending = useRef<string[] | null>(null);
  const timer = useRef(0);
  const running = useRef<Promise<boolean>>(Promise.resolve(true));
  const blocked = useRef<'error' | 'conflict' | null>(null);

  const flush = useCallback((): Promise<boolean> => {
    window.clearTimeout(timer.current);
    running.current = running.current.then(async () => {
      if (blocked.current === 'conflict') return false;
      const codes = waiting.current;
      if (!codes) return blocked.current === null;
      waiting.current = null;
      sending.current = codes;
      setState('saving');
      try {
        base.current = (await savePlan(codes, base.current, { token })).course_codes;
        blocked.current = null;
        if (getToken() !== token) return true; // signed out meanwhile: nothing of this plan stays in the tab
        if (waiting.current) writePendingPlan(owner, { codes: waiting.current, base: base.current });
        else {
          clearPendingPlan();
          setState('saved');
        }
        return true;
      } catch (error) {
        waiting.current ??= codes; // "Save again" retries this plan
        blocked.current = isApiError(error) && error.code === 'PLAN_CHANGED' ? 'conflict' : 'error';
        setState(blocked.current);
        return false;
      } finally {
        sending.current = null;
      }
    });
    return running.current;
  }, [owner, token]);

  const change = useCallback(
    (codes: string[]) => {
      waiting.current = codes;
      writePendingPlan(owner, { codes, base: base.current });
      window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => void flush(), SAVE_AFTER_MS);
    },
    [flush, owner],
  );

  /**
   * Starts from the plan the server has. Returns the plan to show: usually that one, or
   * a change this tab made just before it was closed or refreshed.
   */
  const start = useCallback(
    (saved: string[]): string[] => {
      base.current = saved;
      const pending = readPendingPlan(owner);
      if (!pending) return saved;
      if (samePlan(pending.codes, saved)) {
        clearPendingPlan();
        return saved;
      }
      if (samePlan(pending.base, saved)) change(pending.codes);
      else {
        waiting.current = pending.codes;
        blocked.current = 'conflict';
        setState('conflict');
      }
      return pending.codes;
    },
    [change, owner],
  );

  /** Settles a conflict. Returns the plan to show, or null when the server could not be reached. */
  const settle = useCallback(
    async (keep: 'mine' | 'newer'): Promise<string[] | null> => {
      let saved: string[];
      try {
        saved = (await getSavedPlan()).course_codes;
      } catch {
        return null;
      }
      base.current = saved;
      blocked.current = null;
      const mine = waiting.current;
      if (keep === 'mine' && mine) {
        change(mine);
        await flush();
        return mine;
      }
      waiting.current = null;
      clearPendingPlan();
      setState('idle');
      return saved;
    },
    [change, flush],
  );

  // Leaving the page saves what is still waiting.
  useEffect(() => () => void (waiting.current && flush()), [flush]);
  // Closing or refreshing the tab stops ordinary requests, so the last change goes
  // out with keepalive. If that is lost too, the next load finds it in this tab.
  useEffect(() => {
    const onHide = () => {
      const codes = waiting.current ?? sending.current;
      if (codes && blocked.current !== 'conflict') void savePlan(codes, base.current, { token, keepalive: true }).catch(() => undefined);
    };
    const onSigningOut = () => {
      window.clearTimeout(timer.current);
      if (waiting.current) onHide();
      waiting.current = null;
    };
    window.addEventListener('pagehide', onHide);
    window.addEventListener(SIGNING_OUT_EVENT, onSigningOut);
    return () => {
      window.removeEventListener('pagehide', onHide);
      window.removeEventListener(SIGNING_OUT_EVENT, onSigningOut);
    };
  }, [token]);

  return { state, change, flush, start, settle };
}
