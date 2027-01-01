import type { RiskLevel } from "@/lib/api";
import { cn } from "@/lib/utils";

const COLOR: Record<RiskLevel, string> = { high: "bg-chart-failed", medium: "bg-chart-blocked", low: "bg-chart-passed" };
const NAMES: Record<RiskLevel, string> = { high: "High", medium: "Medium", low: "Low" };

export function RiskLabel({ score, level }: { score: number; level: RiskLevel }) {
  return (
    <span className="inline-flex items-center gap-2 text-sm whitespace-nowrap">
      <span aria-hidden className={cn("size-2 rounded-full", COLOR[level])} />
      <span>
        <span className="font-medium">{NAMES[level]} risk</span>
        <span className="text-muted-foreground">, {score} of 100</span>
      </span>
    </span>
  );
}
