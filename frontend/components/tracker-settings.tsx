"use client";

import { Plug, RefreshCw } from "lucide-react";
import { useState } from "react";
import { api, isActive, messageOf, useApi, type Tracker } from "@/lib/api";
import { plural, when } from "@/lib/utils";
import { Confirm } from "./confirm";
import { FormDialog } from "./form-dialog";
import { useProject } from "./project-frame";
import { Button } from "./ui/button";
import { Field, FormError, Input, Select } from "./ui/field";

const HELP = {
  github: {
    address: "https://github.com/owner/repository",
    token: "In GitHub, open Settings, Developer settings, and create a fine-grained token for this repository with read and write access to Issues. To plan tests for its pull requests, also allow reading Contents and Pull requests.",
  },
  jira: {
    address: "https://your-name.atlassian.net",
    token: "Create an API token in the security settings of your Atlassian account.",
  },
  azure: {
    address: "https://dev.azure.com/organization/project",
    token: "In Azure DevOps, open User settings, Personal access tokens, and create one that can read and write work items.",
  },
};

export function TrackerSettings() {
  const project = useProject();
  const path = `${project.path}/tracker`;
  const { data: tracker, mutate } = useApi<Tracker | null>(path, {
    refreshInterval: (latest) => (isActive(latest?.status) ? 1500 : 0),
  });
  const [error, setError] = useState("");
  if (tracker === undefined) return null;
  const copying = isActive(tracker?.status);

  async function sync() {
    setError("");
    try {
      await api(`${path}/sync`, "POST");
    } catch (e) {
      setError(messageOf(e));
    }
    await mutate();
  }

  return (
    <section className="mt-10">
      <h2 className="text-lg font-semibold">Issue tracker</h2>
      {tracker ? (
        <>
          <p className="mt-1 max-w-prose text-sm text-muted-foreground">
            Connected to {tracker.name}, {tracker.place}. New bugs are compared with its {plural(tracker.issues, "issue")}
            {tracker.synced_at && `, copied ${when(tracker.synced_at)}`}.
          </p>
          {copying && (
            <p role="status" className="mt-1 text-sm">
              Copying issues…
            </p>
          )}
          <FormError>{error || tracker.error}</FormError>
          <div className="mt-3 flex flex-wrap gap-2">
            {project.canEdit && (
              <Button variant="outline" onClick={sync} disabled={copying}>
                <RefreshCw /> Copy issues again
              </Button>
            )}
            {project.isOwner && (
              <>
                <Connect path={path} label="Change connection" onSaved={() => mutate()} />
                <Confirm
                  trigger={<Button variant="ghost">Disconnect</Button>}
                  title={`Disconnect ${tracker.name}?`}
                  description={`The token and the copied issues are deleted here. Nothing changes in ${tracker.name}.`}
                  action="Disconnect"
                  onConfirm={async () => {
                    await api(path, "DELETE");
                    await mutate();
                  }}
                />
              </>
            )}
          </div>
        </>
      ) : (
        <>
          <p className="mt-1 max-w-prose text-sm text-muted-foreground">
            Connect GitHub, Jira or Azure DevOps to send bugs there and to find out whether they were reported before.
            {!project.isOwner && " An owner of this project can do that."}
          </p>
          {project.isOwner && (
            <div className="mt-3">
              <Connect path={path} label="Connect issue tracker" onSaved={() => mutate()} />
            </div>
          )}
        </>
      )}
    </section>
  );
}

function Connect({ path, label, onSaved }: { path: string; label: string; onSaved: () => Promise<unknown> }) {
  const [kind, setKind] = useState<Tracker["kind"]>("github");
  return (
    <FormDialog
      trigger={
        <Button variant="outline">
          <Plug /> {label}
        </Button>
      }
      title={label}
      description="QAMind copies the latest 500 issues to compare new bugs with. It creates an issue only when someone sends a bug."
      action="Connect"
      onSubmit={async (form) => {
        await api(path, "PUT", Object.fromEntries(form));
        await onSaved();
      }}
    >
      <Field label="Tracker">
        {(id) => (
          <Select id={id} name="kind" value={kind} onChange={(e) => setKind(e.target.value as Tracker["kind"])}>
            <option value="github">GitHub Issues</option>
            <option value="jira">Jira Cloud</option>
            <option value="azure">Azure DevOps</option>
          </Select>
        )}
      </Field>
      <Field label="Address">
        {(id) => <Input id={id} name="address" type="url" required placeholder={HELP[kind].address} />}
      </Field>
      {kind === "jira" && (
        <>
          <Field label="Project key" hint="The first part of an issue's number, such as PAY in PAY-12.">
            {(id) => <Input id={id} name="project" required maxLength={100} />}
          </Field>
          <Field label="Email" hint="Of the Atlassian account that the token belongs to.">
            {(id) => <Input id={id} name="email" type="email" required />}
          </Field>
        </>
      )}
      <Field label="Token" hint={`${HELP[kind].token} It is stored encrypted, and nobody can read it here again.`}>
        {(id) => <Input id={id} name="token" type="password" required minLength={5} autoComplete="off" />}
      </Field>
    </FormDialog>
  );
}
