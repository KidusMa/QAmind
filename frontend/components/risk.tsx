import type { RiskLevel } from "@/lib/api";
import { cn } from "@/lib/utils";

const COLOR: Record<RiskLevel, string> = { high: "text-high", medium: "text-medium", low: "text-low" };

const NAMES: Record<RiskLevel, string> = { high: "High", medium: "Medium", low: "Low" };

export function RiskLabel({ score, level }: { score: number; level: RiskLevel }) {
  return (
    <span className="text-sm whitespace-nowrap">
      <span className={cn("font-medium", COLOR[level])}>{NAMES[level]} risk</span>
      <span className="text-muted-foreground tabular-nums">, {score} of 100</span>
    </span>
  );
}
