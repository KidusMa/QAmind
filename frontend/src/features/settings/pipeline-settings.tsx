"use client";

import { Check, Copy, KeyRound } from "lucide-react";
import { useState } from "react";
import { api, messageOf, useApi, type Gate, type PipelineKey } from "@/lib/api";
import { when } from "@/lib/utils";
import { Confirm } from "@/components/shared/confirm";
import { useProject } from "@/components/layout/project-frame";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogTrigger } from "@/components/ui/dialog";
import { Card, CardHeader } from "@/components/ui/card";
import { Details } from "@/components/ui/details";
import { Field, FormError, Input } from "@/components/ui/field";
import { optionsOf, Select } from "@/components/ui/select";

export function ReleaseSettings() {
  const project = useProject();
  const path = `${project.path}/release-gate`;
  const { data: gate, mutate } = useApi<Gate>(path, { revalidateOnFocus: false });
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  if (!gate) return null;

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setError("");
    setSaved(false);
    try {
      const body = { pass_rate: Number(form.get("pass_rate")), severity: form.get("severity") };
      await mutate(await api<Gate>(path, "PUT", body), { revalidate: false });
      setSaved(true);
    } catch (e) {
      setError(messageOf(e));
    }
  }

  return (
    <form onSubmit={submit} onChange={() => setSaved(false)} >
      <Card id="release" className="grid gap-5 p-6">
      <CardHeader
        title="What a release needs"
        description="The dashboard checks both. A build pipeline checks only the tests it ran."
      />
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Tests that pass, in percent">
          {(id) => (
            <Input id={id} name="pass_rate" type="number" min={0} max={100} required defaultValue={gate.pass_rate} />
          )}
        </Field>
        <Field label="No open bug that is">
          {(id) => (
            <Select
              id={id}
              name="severity"
              defaultValue={gate.severity}
              onChange={() => setSaved(false)}
              options={optionsOf({
                critical: "Critical",
                high: "High or worse",
                medium: "Medium or worse",
                low: "Low or worse",
              })}
            />
          )}
        </Field>
      </div>
      <FormError>{error}</FormError>
      <div className="flex items-center gap-3">
        <Button>Save</Button>
        <span role="status" className="text-sm text-muted-foreground">
          {saved && "Saved"}
        </span>
      </div>
      </Card>
    </form>
  );
}

export function PipelineSettings() {
  const project = useProject();
  const path = `${project.path}/keys`;
  const { data: keys, mutate } = useApi<PipelineKey[]>(path);

  return (
    <Card id="pipelines" className="grid gap-5 p-6">
      <CardHeader
        title="Build pipelines"
        description="GitHub Actions, GitLab and others can plan and run this project's tests for every change, and stop when they fail. A key can do only that, and only in this project."
      />
      {!!keys?.length && (
        <ul className="divide-y rounded-lg border">
          {keys.map((k) => (
            <li key={k.id} className="flex items-center justify-between gap-3 px-4 py-3">
              <span className="min-w-0">
                <span className="font-medium break-words">{k.name}</span>
                <span className="block text-sm text-muted-foreground">
                  Created {when(k.created_at)}, {k.last_used_at ? `last used ${when(k.last_used_at)}` : "never used"}
                </span>
              </span>
              <Confirm
                trigger={
                  <Button variant="ghost" size="sm" aria-label={`Delete the key ${k.name}`}>
                    Delete
                  </Button>
                }
                title={`Delete the key “${k.name}”?`}
                description="Pipelines that use it stop working right away."
                action="Delete key"
                done="Key deleted"
                onConfirm={async () => {
                  await api(`${path}/${k.id}`, "DELETE");
                  await mutate();
                }}
              />
            </li>
          ))}
        </ul>
      )}
      <NewKey path={path} onCreated={() => mutate()} />
      <Recipes />
    </Card>
  );
}

function NewKey({ path, onCreated }: { path: string; onCreated: () => void }) {
  const [open, setOpen] = useState(false);
  const [token, setToken] = useState("");
  const [error, setError] = useState("");

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    try {
      const name = new FormData(event.currentTarget).get("name");
      setToken((await api<{ token: string }>(path, "POST", { name })).token);
      onCreated();
    } catch (e) {
      setError(messageOf(e));
    }
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next);
        setToken("");
        setError("");
      }}
    >
      <DialogTrigger asChild>
        <Button variant="outline" className="justify-self-start">
          <KeyRound /> Create a key
        </Button>
      </DialogTrigger>
      {token ? (
        <DialogContent
          title="Copy the key now"
          description="Store it as a secret named QAMIND_KEY in your pipeline. Nobody can see it here again."
        >
          <CopyBox text={token} label="Copy key" />
        </DialogContent>
      ) : (
        <DialogContent title="Create a key">
          <form onSubmit={submit} className="grid gap-4">
            <Field label="Name" hint="Such as the repository that uses it.">
              {(id) => <Input id={id} name="name" required maxLength={200} pattern=".*\S.*" autoComplete="off" />}
            </Field>
            <FormError>{error}</FormError>
            <Button className="justify-self-end">Create</Button>
          </form>
        </DialogContent>
      )}
    </Dialog>
  );
}

function CopyBox({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);
  const [error, setError] = useState("");
  return (
    <div className="grid min-w-0 gap-2">
      <pre className="max-h-96 overflow-auto rounded-lg border bg-muted/60 p-4 font-mono text-xs leading-relaxed" tabIndex={0}>{text}</pre>
      <Button
        type="button"
        size="sm"
        variant="outline"
        className="justify-self-start"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(text);
            setCopied(true);
            setTimeout(() => setCopied(false), 2000);
          } catch {
            setError("Your browser doesn't allow copying here. Select the text and copy it yourself.");
          }
        }}
      >
        {copied ? <Check /> : <Copy />} {copied ? "Copied" : label}
      </Button>
      <FormError>{error}</FormError>
    </div>
  );
}

const DOWNLOAD = "curl -fsSL \"$QAMIND_URL/api/ci/client.py\" -o qamind.py";

const RECIPES: Record<string, { name: string; file: string; text: (url: string) => string }> = {
  github: {
    name: "GitHub Actions",
    file: ".github/workflows/qamind.yml",
    text: (url) => `name: QAMind
on: pull_request

jobs:
  regression:
    runs-on: ${isLocal(url) ? "self-hosted" : "ubuntu-latest"}
    env:
      QAMIND_URL: ${url}
      QAMIND_KEY: \${{ secrets.QAMIND_KEY }}
      BASE: origin/\${{ github.base_ref }}
      TITLE: \${{ github.event.pull_request.title }}
      LINK: \${{ github.event.pull_request.html_url }}
    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0 }
      - uses: actions/setup-python@v5
        with: { python-version: "3.13" }
      # Deploy this branch to the test environment here, so that the tests see the change.
      - shell: bash
        run: |
          ${DOWNLOAD}
          python qamind.py --base "$BASE" --title "$TITLE" --link "$LINK" --junit qamind.xml --investigate
      - if: always()
        uses: actions/upload-artifact@v4
        with: { name: qamind, path: qamind.xml }
`,
  },
  gitlab: {
    name: "GitLab CI",
    file: ".gitlab-ci.yml",
    text: (url) => `# Add QAMIND_KEY under Settings, CI/CD, Variables, as a masked variable.
qamind:
  image: python:3.13
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
  variables:
    GIT_DEPTH: "0"
    QAMIND_URL: ${url}
  script:
    # Deploy this branch to the test environment first, so that the tests see the change.
    - ${DOWNLOAD}
    - git fetch origin "$CI_MERGE_REQUEST_TARGET_BRANCH_NAME"
    - python3 qamind.py --base FETCH_HEAD --title "$CI_MERGE_REQUEST_TITLE" --junit qamind.xml --investigate
  artifacts:
    when: always
    reports: { junit: qamind.xml }
`,
  },
  windows: {
    name: "Your own computer, Windows PowerShell",
    file: "Commands, to run in the folder of your code",
    text: (url) => `$env:QAMIND_URL = "${url}"
$env:QAMIND_KEY = "your-key"
curl.exe -fsSL "$env:QAMIND_URL/api/ci/client.py" -o qamind.py

# The tests that matter for your branch
python qamind.py --base origin/main

# Every test, also those that change data
python qamind.py --tests all --include-changes
`,
  },
  shell: {
    name: "Any other, or macOS and Linux",
    file: "Commands",
    text: (url) => `export QAMIND_URL=${url}
export QAMIND_KEY=your-key
${DOWNLOAD}

# The tests that matter for your branch
python3 qamind.py --base origin/main

# Every test, also those that change data
python3 qamind.py --tests all --include-changes
`,
  },
};
const isLocal = (url: string) => /^https?:\/\/(localhost|127\.|\[::1\])/.test(url);

function Recipes() {
  const [kind, setKind] = useState("github");
  const [open, setOpen] = useState(false);
  const recipe = RECIPES[kind];
  const url = open ? window.location.origin : "";
  return (
    <Details summary="Set up a pipeline" className="min-w-0" onToggle={(e) => setOpen(e.currentTarget.open)}>
      {open && (
        <div className="mt-3 grid min-w-0 gap-3">
          <Field label="Pipeline">
            {(id) => (
              <Select
                id={id}
                value={kind}
                onChange={setKind}
                options={Object.entries(RECIPES).map(([value, r]) => ({ value, label: r.name }))}
              />
            )}
          </Field>
          {isLocal(url) && (kind === "github" || kind === "gitlab") && (
            <p className="text-sm text-medium">
              QAMind runs on your computer, so GitHub&apos;s and GitLab&apos;s own machines can&apos;t reach it. Use a runner
              that you install on this computer, or put QAMind on a server.
            </p>
          )}
          <p className="text-sm">{recipe.file}</p>
          <CopyBox text={recipe.text(url)} label="Copy" />
        </div>
      )}
    </Details>
  );
}
