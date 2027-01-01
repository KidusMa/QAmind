"use client";

import { useEffect } from "react";
import { flushSync } from "react-dom";
import { useStored } from "./use-stored";

export type Theme = "light" | "dark" | "system";

const apply = (theme: Theme) =>
  document.documentElement.classList.toggle(
    "dark",
    theme === "dark" || (theme === "system" && matchMedia("(prefers-color-scheme: dark)").matches),
  );

export function useTheme() {
  const [theme, store] = useStored<Theme>("qamind:theme", "system", { raw: true });

  // Another tab, or the computer itself, can change the theme too.
  useEffect(() => {
    apply(theme);
    if (theme !== "system") return;
    const media = matchMedia("(prefers-color-scheme: dark)");
    const follow = () => apply("system");
    media.addEventListener("change", follow);
    return () => media.removeEventListener("change", follow);
  }, [theme]);

  /** `from` is the point on the screen that the new colours spread from. */
  function setTheme(next: Theme, from?: { x: number; y: number }) {
    const change = () => {
      flushSync(() => store(next));
      apply(next);
    };
    if (!document.startViewTransition || matchMedia("(prefers-reduced-motion: reduce)").matches) return change();
    const root = document.documentElement;
    root.style.setProperty("--theme-x", `${from?.x ?? innerWidth / 2}px`);
    root.style.setProperty("--theme-y", `${from?.y ?? 0}px`);
    root.dataset.themeChange = "";
    document.startViewTransition(change).finished.finally(() => delete root.dataset.themeChange);
  }

  return { theme, setTheme };
}

export const isDark = () => document.documentElement.classList.contains("dark");
