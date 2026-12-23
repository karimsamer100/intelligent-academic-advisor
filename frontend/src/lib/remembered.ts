import { useCallback, useState } from 'react';

/** Kept in memory only, never in the address: a search can hold a student's name. */
export const remembered = new Map<string, unknown>();

/** Like useState, but the value is still there after leaving the page and coming back. */
export function useRemembered<T>(key: string, initial: T): [T, (value: T) => void] {
  const [value, setValue] = useState<T>(() => (remembered.has(key) ? (remembered.get(key) as T) : initial));
  const set = useCallback(
    (next: T) => {
      remembered.set(key, next);
      setValue(next);
    },
    [key],
  );
  return [value, set];
}
