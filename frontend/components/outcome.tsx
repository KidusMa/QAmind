import { Ban, Check, Clock, LoaderCircle, Minus, X } from "lucide-react";
import type { Outcome, Run } from "@/lib/api";
import { cn } from "@/lib/utils";

const OUTCOMES = {
  failed: { label: "Failed", icon: X, color: "text-destructive" },
  blocked: { label: "Blocked", icon: Ban, color: "text-medium" },
  passed: { label: "Passed", icon: Check, color: "text-primary" },
  skipped: { label: "Skipped", icon: Minus, color: "text-muted-foreground" },
  running: { label: "Running", icon: LoaderCircle, color: "text-primary" },
  waiting: { label: "Waiting", icon: Clock, color: "text-muted-foreground" },
} satisfies Record<Outcome, object>;

export function OutcomeLabel({ outcome }: { outcome: Outcome }) {
  const { label, icon: Icon, color } = OUTCOMES[outcome];
  return (
    <span className={cn("inline-flex items-center gap-1.5 text-sm font-medium", color)}>
      <Icon aria-hidden className={cn("size-4", outcome === "running" && "animate-spin")} />
      {label}
    </span>
  );
}

/** What a run found, in words, such as “3 failed, 25 passed”. */
export function Counts({ counts }: { counts: Run["counts"] }) {
  const parts = (Object.keys(OUTCOMES) as Outcome[]).filter((o) => counts[o]);
  return (
    <span className="inline-flex flex-wrap gap-x-3 text-sm">
      {parts.map((o) => (
        <span key={o} className={cn("tabular-nums", OUTCOMES[o].color)}>
          {counts[o]} {OUTCOMES[o].label.toLowerCase()}
        </span>
      ))}
    </span>
  );
}

export const RUN_STATUS: Record<Run["status"], string> = {
  queued: "waiting to start",
  running: "running",
  done: "finished",
  cancelled: "stopped",
  failed: "broke down",
};
