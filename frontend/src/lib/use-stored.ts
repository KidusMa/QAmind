"use client";

import { useCallback, useMemo, useSyncExternalStore } from "react";

const CHANGED = "qamind:stored";

function subscribe(notify: () => void) {
  window.addEventListener("storage", notify);
  window.addEventListener(CHANGED, notify);
  return () => {
    window.removeEventListener("storage", notify);
    window.removeEventListener(CHANGED, notify);
  };
}

function read(key: string) {
  try {
    return localStorage.getItem(key);
  } catch {
    return null; // storage can be turned off
  }
}

/** A setting kept in this browser. Every component that uses the same key stays in step. `initial` must be stable. */
export function useStored<T>(key: string, initial: T, { raw = false } = {}): [T, (value: T) => void] {
  const text = useSyncExternalStore(
    subscribe,
    () => read(key),
    () => null,
  );
  const value = useMemo<T>(() => {
    if (text === null) return initial;
    if (raw) return text as T;
    try {
      return JSON.parse(text) as T;
    } catch {
      return initial;
    }
  }, [text, initial, raw]);
  const set = useCallback(
    (next: T) => {
      try {
        localStorage.setItem(key, raw ? String(next) : JSON.stringify(next));
      } catch {}
      window.dispatchEvent(new Event(CHANGED));
    },
    [key, raw],
  );
  return [value, set];
}
