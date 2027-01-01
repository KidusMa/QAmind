import { cn } from "@/lib/utils";

/** A bar that fills. With `label` it is a progress bar, without it only decoration beside a number. */
export function Progress({ value, label, className }: { value: number; label?: string; className?: string }) {
  return (
    <span
      {...(label
        ? { role: "progressbar", "aria-label": label, "aria-valuenow": Math.round(value), "aria-valuemin": 0, "aria-valuemax": 100 }
        : { "aria-hidden": true })}
      className={cn("block h-1.5 overflow-hidden rounded-full bg-muted", className)}
    >
      <span
        className="block h-full w-full origin-left rounded-full bg-chart-passed transition-transform duration-500"
        style={{ transform: `scaleX(${Math.min(100, Math.max(0, value)) / 100})` }}
      />
    </span>
  );
}
