"use client";

import { Stamp } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useProject } from "@/components/layout/project-frame";
import { StampArt } from "@/components/shared/art";
import { FormDialog } from "@/components/shared/form-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox, Field, Input } from "@/components/ui/field";
import { Empty } from "@/components/ui/states";
import { api, type Assessment, type SignOffReport, type SignOffVerdict } from "@/lib/api";
import { AssessmentList } from "./parts";
import { usePermission } from "./permission";
import { VERDICTS } from "./verdict";

export function SignOffPage() {
  const project = useProject();
  const start = <StartSignOff />;
  return (
    <AssessmentList
      agent="sign_off"
      section="sign-off"
      title="Sign-off"
      description="Everything the agents know about a release, compared with your quality gates, and a recommendation: go, go with conditions, or no-go."
      start={start}
      result={{
        header: "Recommendation",
        cell: (a) => (
          <span className="flex flex-wrap items-center gap-2">
            <Badge tone={VERDICTS[a.verdict as SignOffVerdict].tone}>{VERDICTS[a.verdict as SignOffVerdict].label}</Badge>
            {a.decision && (
              <span className="text-muted-foreground">
                {a.decision.approved ? "approved" : "not approved"} by {a.decision.by}
              </span>
            )}
          </span>
        ),
      }}
      empty={
        <Empty art={<StampArt />} title="No release was judged yet" action={start}>
          What nobody tested shows up as missing, never as passed.
          {project.isOwner && (
            <>
              {" "}
              You choose what is required under{" "}
              <Link href={`${project.path}/settings#gates`} className="text-primary underline underline-offset-4">
                Settings
              </Link>
              .
            </>
          )}
        </Empty>
      }
    />
  );
}

function StartSignOff() {
  const project = useProject();
  const router = useRouter();
  const permission = usePermission();
  const [tests, setTests] = useState(false);
  if (!project.canEdit) return null;

  async function submit(form: FormData) {
    const started = await api<Assessment<SignOffReport>>(`${project.path}/sign-offs`, "POST", {
      title: form.get("title"),
      run_first: ["tests", "security", "performance"].filter((n) => form.get(n)),
      include_changes: !!form.get("include_changes"),
    });
    router.push(`${project.path}/sign-off/${started.id}`);
  }

  return (
    <FormDialog
      trigger={
        <Button>
          <Stamp /> Judge a release
        </Button>
      }
      title="Judge a release"
      description="QAMind uses the latest results of every agent. It can also bring them up to date first."
      action="Start"
      onSubmit={submit}
    >
      <Field label="Release">
        {(id) => <Input id={id} name="title" required maxLength={300} pattern=".*\S.*" placeholder="Version 2.4" />}
      </Field>
      <fieldset className="grid gap-2 text-sm">
        <legend className="mb-2 font-medium">Do again first, one after the other</legend>
        <label className="flex items-start gap-2">
          <Checkbox name="tests" className="mt-0.5" checked={tests} onChange={(e) => setTests(e.target.checked)} />
          Every automated test
        </label>
        {tests && (
          <label className="ml-6.5 flex items-start gap-2">
            <Checkbox name="include_changes" className="mt-0.5" />
            Also those that change data
          </label>
        )}
        <label className="flex items-start gap-2">
          <Checkbox name="security" className="mt-0.5" />
          <span>
            Security scan
            <span className="block text-muted-foreground">
              Of the running application and the latest change. Scan a ZIP file of all the code yourself, under Security.
            </span>
          </span>
        </label>
        <label className="flex items-start gap-2">
          <Checkbox name="performance" className="mt-0.5" disabled={!permission?.allowed} />
          <span>
            Load test
            <span className="block text-muted-foreground">
              {permission?.allowed
                ? "With the settings of your last one, or 10 users for a minute."
                : "An owner has to allow this first, under Settings."}
            </span>
          </span>
        </label>
      </fieldset>
    </FormDialog>
  );
}
