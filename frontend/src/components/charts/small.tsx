import { cn } from "@/lib/utils";

/** The shape of a trend, without numbers. The number stands beside it. */
export function Sparkline({ values, className }: { values: number[]; className?: string }) {
  if (values.length < 2) return null;
  const low = Math.min(...values);
  const spread = Math.max(...values) - low || 1;
  const points = values.map((v, n) => [(100 * n) / (values.length - 1), 26 - (22 * (v - low)) / spread]);
  const line = points.map(([x, y], n) => `${n ? "L" : "M"}${x},${y}`).join("");
  return (
    <span aria-hidden className={cn("relative block h-8", className)}>
      <svg viewBox="0 0 100 30" preserveAspectRatio="none" className="size-full overflow-visible" fill="none">
        <path d={`${line}L100,30L0,30Z`} className="fill-current opacity-10" />
        <path d={line} stroke="currentColor" strokeWidth="1.75" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
      </svg>
      <span
        className="absolute size-2 -translate-1/2 rounded-full bg-current ring-2 ring-card"
        style={{ left: "100%", top: `${(100 * points[points.length - 1][1]) / 30}%` }}
      />
    </span>
  );
}

const PARTS = [
  ["failed", "bg-chart-failed"],
  ["blocked", "bg-chart-blocked"],
  ["passed", "bg-chart-passed"],
  ["running", "bg-primary/40 animate-pulse"],
] as const;

/** How the tests of a run ended, as one bar. The words beside it say the same. */
export function OutcomeBar({ counts, className }: { counts: Partial<Record<string, number>>; className?: string }) {
  const total = Object.values(counts).reduce<number>((sum, n) => sum + (n ?? 0), 0);
  return (
    <span aria-hidden className={cn("flex h-2 gap-0.5 overflow-hidden rounded-full bg-muted", className)}>
      {total > 0 &&
        PARTS.map(([key, color]) => {
          const count = counts[key];
          return count ? (
            <span
              key={key}
              className={cn("block h-full transition-[flex-grow] duration-500", color)}
              style={{ flexGrow: count, flexBasis: 0, minWidth: 3 }}
            />
          ) : null;
        })}
      {total > 0 && <span style={{ flexGrow: (counts.waiting ?? 0) + (counts.skipped ?? 0), flexBasis: 0 }} />}
    </span>
  );
}

/** A ring that fills to `value` percent, with something in the middle. */
export function Ring({
  value,
  tone = "good",
  size = 128,
  label,
  children,
}: {
  value: number;
  tone?: "good" | "bad" | "warning";
  size?: number;
  label: string;
  children: React.ReactNode;
}) {
  const color = { good: "stroke-chart-passed", bad: "stroke-chart-failed", warning: "stroke-chart-blocked" }[tone];
  return (
    <div role="img" aria-label={label} className="relative grid shrink-0 place-items-center" style={{ width: size, height: size }}>
      <svg viewBox="0 0 100 100" className="absolute inset-0 -rotate-90" fill="none" strokeWidth="7">
        <circle cx="50" cy="50" r="45" className="stroke-muted" />
        <circle
          cx="50"
          cy="50"
          r="45"
          pathLength={100}
          strokeLinecap="round"
          strokeDasharray={`${Math.min(100, value)} 100`}
          className={cn("transition-[stroke-dasharray] duration-1000 starting:[stroke-dasharray:0_100]", color, value <= 0 && "opacity-0")}
        />
      </svg>
      <div aria-hidden className="relative text-center">
        {children}
      </div>
    </div>
  );
}
