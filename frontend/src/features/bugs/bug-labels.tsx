import { Badge, type Tone } from "@/components/ui/badge";
import type { BugStatus, BugSummary } from "@/lib/api";

export const BUG_STATUS: Record<BugStatus, string> = {
  draft: "Draft",
  confirmed: "Confirmed",
  fixed: "Fixed",
  rejected: "Not a bug",
};
const STATUS_TONES: Record<BugStatus, Tone> = { draft: "warning", confirmed: "bad", fixed: "good", rejected: "neutral" };

export const SEVERITIES = { critical: "Critical", high: "High", medium: "Medium", low: "Low" };
export const SEVERITY_RANK = { critical: 0, high: 1, medium: 2, low: 3 };

export function StatusBadge({ status }: { status: BugStatus }) {
  return <Badge tone={STATUS_TONES[status]}>{BUG_STATUS[status]}</Badge>;
}

/** Bars that fill with severity, next to the word. */
export function SeverityLabel({
  severity,
  kind = "severity",
}: {
  severity: BugSummary["severity"];
  kind?: "severity" | "priority";
}) {
  const level = 4 - SEVERITY_RANK[severity];
  const color = level > 2 ? "bg-chart-failed" : level === 2 ? "bg-chart-blocked" : "bg-input";
  return (
    <span className="inline-flex items-center gap-2 text-sm whitespace-nowrap">
      <span aria-hidden className="flex items-end gap-0.5">
        {[1, 2, 3, 4].map((n) => (
          <span key={n} className={`w-1 rounded-xs ${n <= level ? color : "bg-border"}`} style={{ height: 3 + n * 2.5 }} />
        ))}
      </span>
      {SEVERITIES[severity]}
      <span className="sr-only"> {kind}</span>
    </span>
  );
}
