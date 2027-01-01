import type { BugStatus, BugSummary } from "@/lib/api";
import { cn } from "@/lib/utils";

export const BUG_STATUS: Record<BugStatus, string> = {
  draft: "Draft",
  confirmed: "Confirmed",
  fixed: "Fixed",
  rejected: "Not a bug",
};

const COLORS = { critical: "text-destructive", high: "text-high", medium: "text-medium", low: "text-low" };

export function SeverityLabel({ severity }: { severity: BugSummary["severity"] }) {
  return (
    <span className={cn("text-sm font-medium capitalize", COLORS[severity])}>
      {severity}
      <span className="sr-only"> severity</span>
    </span>
  );
}
