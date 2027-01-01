import { cn } from "@/lib/utils";

const TONES = {
  neutral: "bg-muted text-muted-foreground",
  good: "bg-primary-soft text-primary",
  bad: "bg-destructive-soft text-destructive",
  warning: "bg-medium-soft text-medium",
};
export type Tone = keyof typeof TONES;

export function Badge({ tone = "neutral", className, ...props }: React.ComponentProps<"span"> & { tone?: Tone }) {
  return (
    <span
      className={cn(
        "inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap [&_svg]:size-3.5",
        TONES[tone],
        className,
      )}
      {...props}
    />
  );
}

/** A dot with a ring that spreads from it, for things that are happening now. */
export function LiveDot({ on = true, className }: { on?: boolean; className?: string }) {
  return (
    <span aria-hidden className={cn("relative inline-flex size-2 shrink-0", className)}>
      {on && <span className="absolute inset-0 animate-live rounded-full bg-chart-passed" />}
      <span className={cn("relative size-2 rounded-full", on ? "bg-chart-passed" : "bg-input")} />
    </span>
  );
}
