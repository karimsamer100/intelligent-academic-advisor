import { useEffect, useRef } from 'react';

const EVERY_MS = 60_000;
/** Coming back to the page fires both `focus` and `visibilitychange`: one read is enough. */
const MIN_GAP_MS = 2_000;

/** Reads again every minute while the page is visible, and as soon as the user comes back to it. */
export function useAutoRefresh(refresh: () => void): void {
  const ref = useRef(refresh);
  ref.current = refresh;
  useEffect(() => {
    let last = 0;
    const now = () => {
      if (document.visibilityState === 'hidden' || Date.now() - last < MIN_GAP_MS) return;
      last = Date.now();
      ref.current();
    };
    const timer = window.setInterval(now, EVERY_MS);
    window.addEventListener('focus', now);
    document.addEventListener('visibilitychange', now);
    return () => {
      window.clearInterval(timer);
      window.removeEventListener('focus', now);
      document.removeEventListener('visibilitychange', now);
    };
  }, []);
}
