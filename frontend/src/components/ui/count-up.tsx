"use client";

import { useEffect, useRef } from "react";

/** A number that counts to its value when it appears or changes. Writes to the page directly, without re-rendering. */
export function CountUp({ value, suffix = "" }: { value: number; suffix?: string }) {
  const box = useRef<HTMLSpanElement>(null);
  const shown = useRef(0);

  useEffect(() => {
    const element = box.current;
    if (!element) return;
    const from = shown.current;
    const write = (n: number) => {
      shown.current = n;
      element.textContent = Math.round(n).toLocaleString() + suffix;
    };
    if (from === value || matchMedia("(prefers-reduced-motion: reduce)").matches) return write(value);
    let frame = 0;
    const start = performance.now();
    const step = (time: number) => {
      const t = Math.min(1, (time - start) / 900);
      write(from + (value - from) * (1 - (1 - t) ** 4));
      if (t < 1) frame = requestAnimationFrame(step);
    };
    frame = requestAnimationFrame(step);
    return () => cancelAnimationFrame(frame);
  }, [value, suffix]);

  return (
    <>
      <span aria-hidden ref={box} />
      <span className="sr-only">
        {value.toLocaleString()}
        {suffix}
      </span>
    </>
  );
}
