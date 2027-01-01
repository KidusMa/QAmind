"use client";

import { useId, ViewTransition, startTransition } from "react";
import { cn } from "@/lib/utils";

/** A few choices side by side, of which one is on. The highlight slides to the new choice. */
export function Segmented<T extends string>({
  label,
  options,
  value,
  onChange,
  className,
}: {
  label: string;
  options: { value: T; label: React.ReactNode }[];
  value: T;
  onChange: (value: T) => void;
  className?: string;
}) {
  const id = useId();
  return (
    <div role="group" aria-label={label} className={cn("inline-flex rounded-lg border bg-muted p-0.5", className)}>
      {options.map((o) => {
        const on = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            aria-pressed={on}
            onClick={() => startTransition(() => onChange(o.value))}
            className={cn(
              "relative inline-flex min-h-8 flex-1 items-center justify-center gap-1.5 rounded-md px-3 text-sm whitespace-nowrap text-muted-foreground transition-colors hover:text-foreground [&_svg]:size-4",
              on && "text-foreground",
            )}
          >
            {on && (
              <ViewTransition name={`segment-${id.replace(/\W/g, "")}`} share="auto" default="none">
                <span aria-hidden className="absolute inset-0 rounded-md bg-card shadow-card dark:bg-input/45" />
              </ViewTransition>
            )}
            <span className="relative inline-flex items-center gap-1.5">{o.label}</span>
          </button>
        );
      })}
    </div>
  );
}
