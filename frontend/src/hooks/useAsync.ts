import { useCallback, useEffect, useRef, useState } from 'react';

export interface AsyncState<T> {
  data: T | undefined;
  error: unknown;
  loading: boolean;
  reload: () => void;
  /** Reads again without a loading or error state: what is on screen stays if it fails. */
  refresh: () => void;
  setData: (data: T) => void;
}

interface Loaded<T> {
  /** Which `deps` the value belongs to: the value of another id is never shown. */
  key: string;
  data?: T;
  error: unknown;
  loading: boolean;
}

/** Loads data once (and again when `deps` change or reload() is called). */
export function useAsync<T>(load: () => Promise<T>, deps: Array<string | number | boolean> = []): AsyncState<T> {
  const key = JSON.stringify(deps);
  const [state, setState] = useState<Loaded<T>>({ key, error: null, loading: true });
  const [run, setRun] = useState({ n: 0, quiet: false });
  const loadRef = useRef(load);
  loadRef.current = load;

  useEffect(() => {
    let alive = true;
    const quiet = run.quiet;
    if (!quiet) setState((s) => ({ key, data: s.key === key ? s.data : undefined, error: null, loading: true }));
    loadRef.current().then(
      (data) => alive && setState({ key, data, error: null, loading: false }),
      (error: unknown) => {
        if (!alive) return;
        setState((s) => {
          const data = s.key === key ? s.data : undefined;
          // A background read that failed changes nothing the user can see.
          if (quiet && data !== undefined) return { ...s, loading: false };
          return { key, data, error, loading: false };
        });
      },
    );
    return () => {
      alive = false;
    };
  }, [run, key]);

  const reload = useCallback(() => setRun((r) => ({ n: r.n + 1, quiet: false })), []);
  const refresh = useCallback(() => setRun((r) => ({ n: r.n + 1, quiet: true })), []);
  const setData = useCallback((data: T) => setState({ key, data, error: null, loading: false }), [key]);
  const current = state.key === key ? state : { data: undefined, error: null, loading: true };
  return { data: current.data, error: current.error, loading: current.loading, reload, refresh, setData };
}
