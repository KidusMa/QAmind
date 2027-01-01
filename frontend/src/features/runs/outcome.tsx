import { Ban, Check, Clock, LoaderCircle, Minus, X } from "lucide-react";
import { Badge, type Tone } from "@/components/ui/badge";
import type { Outcome, Run } from "@/lib/api";
import { cn } from "@/lib/utils";

const OUTCOMES = {
  failed: { label: "Failed", icon: X, tone: "bad", dot: "bg-chart-failed" },
  blocked: { label: "Blocked", icon: Ban, tone: "warning", dot: "bg-chart-blocked" },
  passed: { label: "Passed", icon: Check, tone: "good", dot: "bg-chart-passed" },
  skipped: { label: "Skipped", icon: Minus, tone: "neutral", dot: "bg-input" },
  running: { label: "Running", icon: LoaderCircle, tone: "good", dot: "bg-primary/40" },
  waiting: { label: "Waiting", icon: Clock, tone: "neutral", dot: "bg-input" },
} satisfies Record<Outcome, { label: string; icon: unknown; tone: Tone; dot: string }>;

export function OutcomeLabel({ outcome }: { outcome: Outcome }) {
  const { label, icon: Icon, tone } = OUTCOMES[outcome];
  return (
    <Badge tone={tone}>
      <Icon aria-hidden strokeWidth={2.5} className={cn(outcome === "running" && "animate-spin")} />
      {label}
    </Badge>
  );
}

/** What a run found, in words, such as “3 failed, 25 passed”. */
export function Counts({ counts, className }: { counts: Run["counts"]; className?: string }) {
  const parts = (Object.keys(OUTCOMES) as Outcome[]).filter((o) => counts[o]);
  return (
    <span className={cn("inline-flex flex-wrap gap-x-3 text-sm", className)}>
      {parts.map((o) => (
        <span key={o} className="inline-flex items-center gap-1.5 whitespace-nowrap">
          <span aria-hidden className={cn("size-2 rounded-full", OUTCOMES[o].dot)} />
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
