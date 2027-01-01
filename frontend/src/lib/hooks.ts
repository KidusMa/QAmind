"use client";

import { useEffect, useEffectEvent, useSyncExternalStore } from "react";

/** The title of the browser tab, for pages that only know it once their data is there. */
export function useTitle(title: string | undefined) {
  useEffect(() => {
    if (title) document.title = `${title} · QAMind AI`;
  }, [title]);
}

const typing = (target: EventTarget | null) =>
  target instanceof HTMLElement &&
  (target.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(target.tagName)) &&
  !(target instanceof HTMLInputElement && ["checkbox", "radio", "button"].includes(target.type));

/** Calls `onKey` for keys pressed outside of text fields and open dialogs. */
export function useKeys(onKey: (event: KeyboardEvent) => void) {
  const handle = useEffectEvent((event: KeyboardEvent) => {
    if (event.defaultPrevented || typing(event.target)) return;
    if (document.querySelector("[role=dialog],[role=menu],[role=listbox]")) return;
    onKey(event);
  });
  useEffect(() => {
    window.addEventListener("keydown", handle);
    return () => window.removeEventListener("keydown", handle);
  }, []);
}

const never = () => () => {};
/** “⌘” on Apple devices, “Ctrl” elsewhere. */
export const useModKey = () =>
  useSyncExternalStore(
    never,
    () => (/Mac|iPhone|iPad/.test(navigator.userAgent) ? "⌘" : "Ctrl"),
    () => "Ctrl",
  );
