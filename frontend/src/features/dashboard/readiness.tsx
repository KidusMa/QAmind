import { Check, HelpCircle, X } from "lucide-react";
import Link from "next/link";
import { Ring } from "@/components/charts/small";
import { Card } from "@/components/ui/card";
import type { DashboardData } from "@/lib/api";
import { cn } from "@/lib/utils";

const VERDICTS = {
  ready: { text: "Ready to release", tone: "good", light: "var(--glow-1)" },
  not_ready: { text: "Not ready to release", tone: "bad", light: "var(--chart-failed)" },
  unknown: { text: "Not enough known to release", tone: "warning", light: "var(--glow-3)" },
} as const;
const STATES = {
  passed: { label: "Met:", icon: Check, color: "bg-primary-soft text-primary" },
  failed: { label: "Not met:", icon: X, color: "bg-destructive-soft text-destructive" },
  unknown: { label: "Not known:", icon: HelpCircle, color: "bg-medium-soft text-medium" },
};

/** The one question the dashboard answers, with its reasons. */
export function Readiness({ data, settings }: { data: DashboardData; settings?: string }) {
  const verdict = VERDICTS[data.verdict];
  const met = data.checks.filter((c) => c.state === "passed").length;
  return (
    <Card aria-label="Release readiness" className="relative isolate overflow-hidden p-5 sm:p-7">
      <span
        aria-hidden
        className="absolute -top-40 -left-24 -z-10 size-96 animate-drift rounded-full opacity-(--glow-strength) blur-3xl"
        style={{ background: `radial-gradient(circle, ${verdict.light}, transparent 65%)` }}
      />
      <span
        aria-hidden
        className="absolute -right-24 -bottom-48 -z-10 size-96 animate-drift rounded-full opacity-(--glow-strength) blur-3xl [animation-direction:alternate-reverse]"
        style={{ background: "radial-gradient(circle, var(--glow-2), transparent 65%)" }}
      />
      <div className="flex flex-col gap-6 sm:flex-row sm:items-center sm:gap-8">
        <Ring
          value={(100 * met) / Math.max(1, data.checks.length)}
          tone={verdict.tone}
          size={136}
          label={`${met} of ${data.checks.length} conditions are met`}
        >
          <p className="text-3xl font-semibold tracking-tight">
            {met}
            <span className="text-lg text-muted-foreground">/{data.checks.length}</span>
          </p>
          <p className="text-xs text-muted-foreground">met</p>
        </Ring>
        <div className="min-w-0 flex-1">
          <h2 className="text-2xl font-semibold tracking-tight sm:text-3xl">{verdict.text}</h2>
          <ul className="mt-4 grid gap-x-8 gap-y-3 md:grid-cols-2">
            {data.checks.map((c, n) => {
              const { label, icon: Icon, color } = STATES[c.state];
              return (
                <li key={c.title} className="flex animate-rise gap-3 stagger" style={{ "--i": n + 2 } as React.CSSProperties}>
                  <span className={cn("mt-0.5 grid size-5 shrink-0 place-items-center rounded-full", color)}>
                    <Icon className="size-3" strokeWidth={3} role="img" aria-label={label} />
                  </span>
                  <span className="text-sm">
                    <span className="font-medium">{c.title}</span>
                    <span className="block text-muted-foreground">{c.detail}</span>
                  </span>
                </li>
              );
            })}
          </ul>
          {settings && (
            <p className="mt-4 text-sm text-muted-foreground">
              You set what a release needs under{" "}
              <Link href={settings} className="text-primary underline underline-offset-4">
                Settings
              </Link>
              .
            </p>
          )}
        </div>
      </div>
    </Card>
  );
}
