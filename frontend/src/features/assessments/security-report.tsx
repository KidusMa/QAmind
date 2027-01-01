"use client";

import { RulesNote, SECURITY_STEPS } from "@/components/shared/agent-steps";
import { Badge, type Tone } from "@/components/ui/badge";
import { Card, CardHeader } from "@/components/ui/card";
import { Details } from "@/components/ui/details";
import type { CheckState, SecurityReport } from "@/lib/api";
import { plural } from "@/lib/utils";
import { AssessmentDetail, Findings } from "./parts";

const STATES: Record<CheckState, { label: string; tone: Tone }> = {
  problem: { label: "Problems", tone: "bad" },
  ok: { label: "Nothing found", tone: "good" },
  not_checked: { label: "Not checked", tone: "neutral" },
};

export function SecurityDetail({ id }: { id: string }) {
  return (
    <AssessmentDetail<SecurityReport>
      id={id}
      name="Security scan"
      labels={SECURITY_STEPS}
      working="Scanning the security"
    >
      {(r, a) => <Report r={r} id={id} rules={a.engine === "rules"} />}
    </AssessmentDetail>
  );
}

function Report({ r, id, rules }: { r: SecurityReport; id: string; rules: boolean }) {
  const looked = [
    r.files > 0 && plural(r.files, r.partial ? "changed file" : "file"),
    r.packages > 0 && plural(r.packages, "package"),
    r.requests > 0 && plural(r.requests, "request"),
  ].filter(Boolean);
  const names = Object.fromEntries(r.owasp.map((c) => [c.code, `${c.code} ${c.name}`]));
  return (
    <>
      {rules && (
        <RulesNote>
          Known patterns were compared with your code, and requests were sent to the application. Fixed rules can miss
          mistakes in how your application thinks, so “nothing found” doesn&apos;t mean “safe”.
        </RulesNote>
      )}
      <Card aria-label="Result" className="animate-rise p-5">
        <p className="max-w-prose font-medium">{r.summary}</p>
        {looked.length > 0 && <p className="mt-1 text-sm text-muted-foreground">Looked at {looked.join(", ")}.</p>}
      </Card>
      <Card aria-label="OWASP Top 10" className="mt-5 p-5">
        <CardHeader title="OWASP Top 10 (2025)" description="The most important risks of web applications." />
        <ul className="mt-3 divide-y">
          {r.owasp.map((c) => (
            <li key={c.code} className="py-2.5 last:pb-0">
              <Details
                summary={
                  <span className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
                    <span>
                      <span className="text-muted-foreground tabular-nums">{c.code}</span> {c.name}
                    </span>
                    <Badge tone={STATES[c.state].tone}>
                      {c.state === "problem" ? plural(c.findings || 1, "finding") : STATES[c.state].label}
                    </Badge>
                  </span>
                }
              >
                <ul className="mt-2 grid gap-2 pl-6 text-sm">
                  {c.checks.map((x, n) => (
                    <li key={n}>
                      <span className="font-medium">{x.title}</span>
                      <span className="text-muted-foreground">
                        : {STATES[x.state].label.toLowerCase()}. {x.detail}
                      </span>
                    </li>
                  ))}
                </ul>
              </Details>
            </li>
          ))}
        </ul>
      </Card>
      <Findings assessment={id} agent="security" findings={r.findings} categoryOf={(f) => names[f.category] ?? f.category} />
    </>
  );
}
