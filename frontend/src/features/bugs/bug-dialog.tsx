"use client";

import { api, type Bug } from "@/lib/api";
import { FormDialog } from "@/components/shared/form-dialog";
import { Field, Input, Textarea } from "@/components/ui/field";
import { optionsOf, Select } from "@/components/ui/select";
import { SEVERITIES } from "./bug-labels";

const PRIORITIES = { high: "High", medium: "Medium", low: "Low" };

/** Add a bug, or change `bug`. */
export function BugDialog({
  path,
  bug,
  trigger,
  onSaved,
}: {
  path: string;
  bug?: Bug;
  trigger: React.ReactNode;
  onSaved: (bug: Bug) => Promise<unknown> | void;
}) {
  async function submit(form: FormData) {
    const { steps, ...values } = Object.fromEntries(form);
    const lines = String(steps)
      .split("\n")
      .map((line) => line.trim())
      .filter(Boolean);
    const saved = await api<Bug>(bug ? `${path}/${bug.id}` : path, bug ? "PUT" : "POST", { ...values, steps: lines });
    await onSaved(saved);
  }

  const area = (label: string, name: keyof Bug, rows: number, hint?: string) => (
    <Field label={label} hint={hint}>
      {(id) => <Textarea id={id} name={name} rows={rows} defaultValue={bug ? String(bug[name]) : ""} />}
    </Field>
  );

  return (
    <FormDialog
      wide
      trigger={trigger}
      title={bug ? `Edit BUG-${bug.number}` : "New bug"}
      action={bug ? "Save changes" : "Add bug"}
      done={bug ? `BUG-${bug.number} saved` : "Bug added"}
      onSubmit={submit}
    >
      <Field label="Title">
        {(id) => <Input id={id} name="title" required maxLength={300} defaultValue={bug?.title} />}
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Severity" hint="How much damage it does.">
          {(id) => (
            <Select id={id} name="severity" defaultValue={bug?.severity ?? "medium"} options={optionsOf(SEVERITIES)} />
          )}
        </Field>
        <Field label="Priority" hint="How soon it should be fixed.">
          {(id) => (
            <Select id={id} name="priority" defaultValue={bug?.priority ?? "medium"} options={optionsOf(PRIORITIES)} />
          )}
        </Field>
      </div>
      {area("Environment", "environment", 2)}
      <Field label="Steps to reproduce" hint="One per line.">
        {(id) => <Textarea id={id} name="steps" rows={5} defaultValue={bug?.steps.join("\n")} />}
      </Field>
      {area("Expected result", "expected", 2)}
      {area("Actual result", "actual", 2)}
      {area("Probable cause", "root_cause", 3)}
      {area("Suggested fix", "suggested_fix", 2)}
      {area("Logs", "logs", 4)}
    </FormDialog>
  );
}
