"use client";

import { ScanEye } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useProject } from "@/components/layout/project-frame";
import { DesignArt } from "@/components/shared/art";
import { FormDialog } from "@/components/shared/form-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox, Field, Input, Textarea } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { Empty } from "@/components/ui/states";
import { api, useApi, type Assessment, type DesignListed, type Screen, type VisualReport } from "@/lib/api";
import { AssessmentList, countsInWords } from "./parts";

const MOST = 4;

export function VisualPage() {
  const start = <StartComparison />;
  return (
    <AssessmentList
      agent="visual"
      section="visual"
      title="Visual comparisons"
      description="How a page of the running application differs from its design in Figma: spacing, fonts, colours, sizes, and what is missing."
      start={start}
      result={{
        header: "Differences",
        cell: (a) => <Badge tone={a.verdict === "passed" ? "good" : "bad"}>{countsInWords(a.counts ?? {}).replace("findings", "differences")}</Badge>,
      }}
      empty={
        <Empty art={<DesignArt />} title="Nothing was compared yet" action={start}>
          Choose the desktop and the phone version of a screen, and say which page was built from them. QAMind opens the page at
          both sizes and measures what is different.
        </Empty>
      }
    />
  );
}

function StartComparison() {
  const project = useProject();
  const router = useRouter();
  const { data: all } = useApi<DesignListed[]>(`${project.path}/designs`, { revalidateOnFocus: false });
  const designs = all?.filter((d) => d.imports > 0 && d.source !== "images") ?? [];
  const [chosen, setDesign] = useState<string>();
  const design = designs.find((d) => d.id === chosen) ?? designs[0];
  if (!project.canEdit) return null;

  async function submit(form: FormData) {
    const screens = form.getAll("screen").map(Number);
    if (!screens.length) throw new Error("Choose at least one screen.");
    if (screens.length > MOST) throw new Error(`Choose at most ${MOST} screens.`);
    const started = await api<Assessment<VisualReport>>(`${project.path}/visual-comparisons`, "POST", {
      design_id: design.id,
      screens,
      path: form.get("path"),
      steps: String(form.get("steps")).split("\n"),
      check_words: !form.get("other_data"),
    });
    router.push(`${project.path}/visual/${started.id}`);
  }

  return (
    <FormDialog
      trigger={
        <Button disabled={!designs.length} title={all && !designs.length ? "Import a design from Figma first, under Designs." : undefined}>
          <ScanEye /> Compare a page
        </Button>
      }
      title="Compare a page with its design"
      description="The page is opened at the size of each screen you choose. Nothing is sent to an AI model."
      action="Start"
      onSubmit={submit}
      wide
    >
      <Field label="Design">
        {(id) => (
          <Select id={id} value={design?.id} onChange={setDesign} options={designs.map((d) => ({ value: d.id, label: d.title }))} />
        )}
      </Field>
      {design && <Screens key={design.id} path={`${project.path}/designs/${design.id}/screens`} />}
      <Field label="Page" hint="The path on the application that is set on the Runs page, under “Where tests run”.">
        {(id) => <Input id={id} name="path" required pattern="/.*" title="Start with a /" placeholder="/send-money" />}
      </Field>
      <Field
        label="Steps to the screen (optional)"
        hint="For a page behind a sign-in, or a screen that opens after a click. One step on each line, as in browser tests. The screen at the end is compared."
      >
        {(id) => (
          <Textarea
            id={id}
            name="steps"
            rows={4}
            className="font-mono"
            placeholder={'fill field "Email" with "{{email}}"\nfill field "Password" with "{{password}}"\nclick button "Sign in"\nsee heading "Send money"'}
          />
        )}
      </Field>
      <label className="flex items-start gap-2 text-sm">
        <Checkbox name="other_data" className="mt-0.5" />
        <span>
          The page shows other data than the design
          <span className="block text-muted-foreground">Then QAMind compares how texts look, and not what they say.</span>
        </span>
      </label>
    </FormDialog>
  );
}

function Screens({ path }: { path: string }) {
  const { data: screens, error } = useApi<Screen[]>(path, { revalidateOnFocus: false });
  return (
    <fieldset className="grid gap-2">
      <legend className="mb-1.5 text-sm font-medium">Screens, such as the desktop and the phone version of one page</legend>
      {error && <p className="text-sm text-destructive">The screens could not be loaded.</p>}
      <div className="grid max-h-52 gap-2 overflow-y-auto">
        {screens?.map((s) => (
          <label key={s.number} className="flex items-start gap-2 text-sm">
            <Checkbox name="screen" value={s.number} defaultChecked={screens.length <= 2} className="mt-0.5" />
            <span className="min-w-0 break-words">
              {s.name}{" "}
              <span className="whitespace-nowrap text-muted-foreground">
                {Math.round(s.width)} × {Math.round(s.height)}
              </span>
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
