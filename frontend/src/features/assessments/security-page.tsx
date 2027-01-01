"use client";

import { ShieldCheck } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useProject } from "@/components/layout/project-frame";
import { ShieldArt } from "@/components/shared/art";
import { FormDialog } from "@/components/shared/form-dialog";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox, Field, Input } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { Empty } from "@/components/ui/states";
import { api, useApi, type Assessment, type ChangeSummary, type SecurityReport } from "@/lib/api";
import { AssessmentList, countsInWords } from "./parts";
import { PermissionNote, usePermission } from "./permission";

export function SecurityPage() {
  const start = <StartScan />;
  return (
    <AssessmentList
      agent="security"
      section="security"
      title="Security"
      description="Weaknesses in your code, its packages and the running application, sorted by the OWASP Top 10."
      start={start}
      above={<PermissionNote what="You can scan code now. Checking the running application needs an owner’s permission." />}
      result={{
        header: "Findings",
        cell: (a) => {
          const counts = a.counts ?? {};
          const bad = ("critical" in counts && counts.critical) || ("high" in counts && counts.high);
          return <Badge tone={bad ? "bad" : Object.values(counts).some(Boolean) ? "warning" : "good"}>{countsInWords(counts)}</Badge>;
        },
      }}
      empty={
        <Empty art={<ShieldArt />} title="Nothing was scanned yet" action={start}>
          Give QAMind a ZIP file of your code, or let it check the running application. The code is deleted after the scan.
        </Empty>
      }
    />
  );
}

function StartScan() {
  const project = useProject();
  const router = useRouter();
  const permission = usePermission();
  const { data: changes } = useApi<ChangeSummary[]>(`${project.path}/changes`, { revalidateOnFocus: false });
  const [code, setCode] = useState("zip");
  const [wanted, setProbe] = useState(true);
  if (!project.canEdit) return null;
  const probe = wanted && !!permission?.allowed;

  async function submit(form: FormData) {
    const body = new FormData();
    if (probe) body.set("probe", "true");
    if (probe && form.get("include_changes")) body.set("include_changes", "true");
    if (code === "zip") {
      const file = form.get("file");
      if (file instanceof File && file.size) body.set("file", file);
      if (form.get("lookup")) body.set("lookup_packages", "true");
    } else {
      body.set("change_id", String(form.get("change")));
    }
    if (!probe && code === "zip" && !body.has("file")) throw new Error("Choose a ZIP file of your code.");
    const started = await api<Assessment<SecurityReport>>(`${project.path}/security-scans`, "POST", body);
    router.push(`${project.path}/security/${started.id}`);
  }

  return (
    <FormDialog
      trigger={
        <Button>
          <ShieldCheck /> Scan the security
        </Button>
      }
      title="Scan the security"
      description="A scan finds known kinds of mistakes. It doesn’t replace a penetration test by an expert."
      action="Start"
      onSubmit={submit}
      wide
    >
      {!!changes?.length && (
        <Field label="Code">
          {(id) => (
            <Select
              id={id}
              value={code}
              onChange={setCode}
              options={[
                { value: "zip", label: "All of the code, as a ZIP file" },
                { value: "change", label: "Only what a change adds" },
              ]}
            />
          )}
        </Field>
      )}
      {code === "zip" ? (
        <>
          <Field label="ZIP file of the code" hint="On GitHub: Code, Download ZIP. Leave out node_modules and data.">
            {(id) => <Input id={id} name="file" type="file" accept=".zip" className="h-auto py-1.5" />}
          </Field>
          <label className="flex items-start gap-2 text-sm">
            <Checkbox name="lookup" className="mt-0.5" />
            <span>
              Look up known vulnerabilities of the packages
              <span className="block text-muted-foreground">
                This sends the names and versions of the packages to osv.dev, a public list. Nothing else is sent.
              </span>
            </span>
          </label>
        </>
      ) : (
        <Field label="Change">
          {(id) => (
            <Select
              id={id}
              name="change"
              defaultValue={changes?.[0]?.id}
              options={(changes ?? []).map((c) => ({ value: c.id, label: `${c.number}: ${c.title}` }))}
            />
          )}
        </Field>
      )}
      <div className="grid gap-2 border-t pt-4 text-sm">
        <label className="flex items-start gap-2">
          <Checkbox
            className="mt-0.5"
            checked={probe}
            disabled={!permission?.allowed}
            onChange={(e) => setProbe(e.target.checked)}
          />
          <span>
            Check the running application
            <span className="block text-muted-foreground">
              {permission?.allowed
                ? `At most 400 requests, one after the other, to ${[permission.api_url, permission.app_url].filter(Boolean).join(" and ")}.`
                : "An owner has to allow this first, under Settings."}
            </span>
          </span>
        </label>
        {probe && (
          <label className="flex items-start gap-2">
            <Checkbox name="include_changes" className="mt-0.5" />
            <span>
              Also try requests that change data
              <span className="block text-muted-foreground">Only for a test system whose data you can lose.</span>
            </span>
          </label>
        )}
        {probe && permission && !permission.other_token && (
          <p className="text-muted-foreground">
            Add a variable other_token with the token of a second test account under Runs. Then QAMind also checks that people
            can’t open each other’s data.
          </p>
        )}
      </div>
    </FormDialog>
  );
}
