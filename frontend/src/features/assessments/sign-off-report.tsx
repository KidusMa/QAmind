"use client";

import { CircleCheck, CircleX, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useProject } from "@/components/layout/project-frame";
import { SIGN_OFF_STEPS } from "@/components/shared/agent-steps";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Details } from "@/components/ui/details";
import { Field, FormError, Textarea } from "@/components/ui/field";
import { api, messageOf, type Assessment, type SignOffReport, type SignOffVerdict } from "@/lib/api";
import { cn, plural, when } from "@/lib/utils";
import { AssessmentDetail, milliseconds } from "./parts";
import { STATES, VERDICTS } from "./verdict";

const LOOK: Record<SignOffVerdict, { icon: typeof CircleCheck; className: string }> = {
  go: { icon: CircleCheck, className: "bg-primary-soft text-primary" },
  conditions: { icon: TriangleAlert, className: "bg-medium-soft text-medium" },
  no_go: { icon: CircleX, className: "bg-destructive-soft text-destructive" },
};

export function SignOffDetail({ id }: { id: string }) {
  return (
    <AssessmentDetail<SignOffReport>
      id={id}
      name="Sign-off"
      labels={SIGN_OFF_STEPS}
      working="Judging the release"
      only={(step, a) => !step.startsWith("run_") || !!a.settings.run_first?.includes(step.slice(4))}
    >
      {(r, a, refresh) => <Report r={r} a={a} refresh={refresh} />}
    </AssessmentDetail>
  );
}

function Report({
  r,
  a,
  refresh,
}: {
  r: SignOffReport;
  a: Assessment<SignOffReport>;
  refresh: (next: Assessment<SignOffReport>) => void;
}) {
  const project = useProject();
  const { icon: Icon, className } = LOOK[r.verdict];
  const required = new Set(r.gates.filter((g) => g.required).map((g) => g.area));
  return (
    <>
      <Card aria-label="Recommendation" className="flex animate-rise flex-wrap items-start gap-x-5 gap-y-4 p-5 sm:flex-nowrap">
        <span className={cn("grid size-14 shrink-0 place-items-center rounded-2xl", className)}>
          <Icon aria-hidden className="size-7" />
        </span>
        <div className="min-w-0">
          <h2 className="text-2xl font-semibold tracking-tight">{VERDICTS[r.verdict].label}</h2>
          <p className="mt-1 max-w-prose">{r.summary}</p>
        </div>
      </Card>
      <Decision a={a} verdict={r.verdict} refresh={refresh} />
      <Reasons title="What blocks the release" items={r.blockers} tone="border-l-destructive" />
      <Reasons title="Conditions" items={r.conditions} tone="border-l-medium" />
      <section aria-label="Evidence" className="mt-8">
        <h2 className="text-lg font-semibold tracking-tight">Evidence</h2>
        <Card className="mt-3">
          <ul className="divide-y">
            {r.evidence.map((e) => (
              <li key={e.area} className="px-5 py-4">
                <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
                  <h3 className="font-medium">
                    {e.link !== null ? (
                      <Link href={project.path + e.link} className="hover:text-primary hover:underline">
                        {e.title}
                      </Link>
                    ) : (
                      e.title
                    )}
                    {required.has(e.area) && <span className="text-sm font-normal text-muted-foreground"> (required)</span>}
                  </h3>
                  <Badge tone={STATES[e.state].tone}>{STATES[e.state].label}</Badge>
                </div>
                <p className="mt-1 max-w-prose text-sm break-words">{e.detail}</p>
                {e.problems.length > 0 && (
                  <ul className="mt-2 grid max-w-prose list-disc gap-1 pl-5 text-sm break-words">
                    {e.problems.map((p) => (
                      <li key={p}>{p}</li>
                    ))}
                  </ul>
                )}
                <p className="mt-1.5 text-sm text-muted-foreground">
                  {[...e.facts, e.agents.length > 0 && `From ${e.agents.join(" and ")}`, e.at && when(e.at)]
                    .filter(Boolean)
                    .join(". ")}
                </p>
              </li>
            ))}
          </ul>
        </Card>
      </section>
      {r.accepted.length > 0 && (
        <Details summary={`${plural(r.accepted.length, "finding")} left out, because your team called them wrong`} className="mt-5 text-sm">
          <ul className="mt-2 grid gap-1 pl-6 break-words">
            {r.accepted.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        </Details>
      )}
      <Details summary="The quality gates at that time" className="mt-3 text-sm">
        <ul className="mt-2 grid gap-1 pl-6">
          <li>At least {r.pass_rate}% of the tests passed</li>
          <li>No open bug from {r.bug_severity} up</li>
          <li>Under load, 95% of the answers within {milliseconds(r.settings.p95_ms)}, and at most {r.settings.error_rate}% errors</li>
          <li>No security finding from {r.settings.security_severity} up</li>
          <li>Accessibility of the designs at least {r.settings.accessibility} of 100</li>
          <li>At least {r.settings.coverage}% of the requirements with a test</li>
          <li>Evidence not older than {plural(r.settings.max_age_days, "day")}</li>
        </ul>
      </Details>
    </>
  );
}

function Reasons({ title, items, tone }: { title: string; items: SignOffReport["blockers"]; tone: string }) {
  if (!items.length) return null;
  return (
    <section aria-label={title} className="mt-8">
      <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
      <ul className="mt-3 grid gap-3">
        {items.map((c) => (
          <li key={c.area}>
            <Card className={cn("border-l-4 px-5 py-4 text-sm", tone)}>
              <p className="max-w-prose font-medium break-words">{c.title}</p>
              {c.action && <p className="mt-1 max-w-prose text-muted-foreground">{c.action}</p>}
            </Card>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** QAMind recommends. An owner decides, and says why if they see it differently. */
function Decision({
  a,
  verdict,
  refresh,
}: {
  a: Assessment<SignOffReport>;
  verdict: SignOffVerdict;
  refresh: (next: Assessment<SignOffReport>) => void;
}) {
  const project = useProject();
  const [changing, setChanging] = useState(false);
  const [note, setNote] = useState(a.decision?.note ?? "");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function decide(approved: boolean) {
    setBusy(true);
    setError("");
    try {
      refresh(await api(`${project.path}/assessments/${a.id}/decision`, "PUT", { approved, note }));
      setChanging(false);
    } catch (e) {
      setError(messageOf(e));
    }
    setBusy(false);
  }

  return (
    <Card aria-label="Decision" className="mt-5 p-5">
      <CardHeader
        title={a.decision ? (a.decision.approved ? "Approved" : "Not approved") : "Decision"}
        description={
          a.decision
            ? `By ${a.decision.by}, ${when(a.decision.at)}`
            : project.isOwner
              ? "This is a recommendation. You decide."
              : "This is a recommendation. An owner of this project decides."
        }
      >
        {a.decision && project.isOwner && !changing && (
          <Button size="sm" variant="outline" onClick={() => setChanging(true)}>
            Change
          </Button>
        )}
      </CardHeader>
      {a.decision?.note && !changing && <p className="mt-3 max-w-prose text-sm break-words whitespace-pre-wrap">{a.decision.note}</p>}
      {project.isOwner && (!a.decision || changing) && (
        <div className="mt-4 grid gap-3">
          <Field label="Reason" hint={verdict === "go" ? undefined : "Needed if you approve against the recommendation or with conditions."}>
            {(id) => <Textarea id={id} rows={2} maxLength={5000} value={note} onChange={(e) => setNote(e.target.value)} />}
          </Field>
          <FormError>{error}</FormError>
          <div className="flex flex-wrap gap-2">
            <Button busy={busy} onClick={() => decide(true)}>
              Approve the release
            </Button>
            <Button variant="outline" disabled={busy} onClick={() => decide(false)}>
              Don’t approve
            </Button>
          </div>
        </div>
      )}
    </Card>
  );
}
