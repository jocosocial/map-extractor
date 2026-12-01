import {useState} from 'react';

/**
 * useState that's remembered in this browser. Storage can be missing or blocked (private windows,
 * cleared site data), in which case it quietly behaves like plain useState.
 */
export const usePersistentState = <T>(key: string, initial: T) => {
  const [value, setValue] = useState<T>(() => {
    try {
      const stored = localStorage.getItem(key);
      return stored === null ? initial : (JSON.parse(stored) as T);
    } catch {
      return initial;
    }
  });

  const update = (next: T) => {
    setValue(next);
    try {
      localStorage.setItem(key, JSON.stringify(next));
    } catch {
      // Not saved; the setting still applies for this visit.
    }
  };

  return [value, update] as const;
};
