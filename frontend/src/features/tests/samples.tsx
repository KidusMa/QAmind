"use client";

import { ClipboardPaste, Star, X } from "lucide-react";
import { useProject } from "@/components/layout/project-frame";
import { FormDialog } from "@/components/shared/form-dialog";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Field, Textarea } from "@/components/ui/field";
import { toast } from "@/components/ui/toast";
import { api, messageOf, type TestCase } from "@/lib/api";
import { plural } from "@/lib/utils";

/** Use tests as samples, or stop doing that. */
export async function chooseSamples(path: string, tests: TestCase[], sample: boolean, onSaved: () => Promise<unknown>) {
  try {
    await api(`${path}/samples/choose`, "POST", { ids: tests.map((t) => t.id), sample });
    await onSaved();
    const names = tests.length === 1 ? `TC-${tests[0].number}` : plural(tests.length, "test");
    toast.success(sample ? `New tests will follow ${names}` : `${names} no longer used as a sample`);
  } catch (e) {
    toast.error(messageOf(e));
  }
}

const COLUMNS = "Priority, Test Scenario, Descriptions, Preconditions, Test Steps, Expected Result, Actual Result";

export function PasteSamples({ path, onSaved }: { path: string; onSaved: () => Promise<unknown> }) {
  return (
    <FormDialog
      wide
      trigger={
        <Button variant="outline">
          <ClipboardPaste /> Paste samples
        </Button>
      }
      title="Paste sample test cases"
      description="Copy the rows from Excel or Google Sheets, with the column names, and paste them here. They also become tests of this project."
      action="Add samples"
      done="Samples added"
      onSubmit={async (form) => {
        await api(`${path}/samples`, "POST", { text: form.get("text") });
        await onSaved();
      }}
    >
      <Field label="Sample test cases" hint={`Columns: ${COLUMNS}. Test Data and Category are understood too.`}>
        {(id) => (
          <Textarea id={id} name="text" rows={10} required maxLength={200_000} spellCheck={false} className="font-mono text-xs" />
        )}
      </Field>
    </FormDialog>
  );
}

/** The tests that show how new ones should be written. */
export function SamplesCard({
  path,
  tests,
  onOpen,
  onSaved,
}: {
  path: string;
  tests: TestCase[];
  onOpen: (id: string) => void;
  onSaved: () => Promise<unknown>;
}) {
  const { canEdit } = useProject();
  const samples = tests.filter((t) => t.sample);
  if (!samples.length && !canEdit) return null;
  return (
    <Card aria-label="Sample test cases" className="mb-6 p-5 text-sm">
      <CardHeader
        title="Sample test cases"
        description={
          samples.length
            ? "New test cases copy their structure, wording and format."
            : "Show QAMind how you write test cases. Paste one or more good ones, or open a test and choose “Use as sample”. New test cases then copy their structure, wording and format."
        }
      >
        {canEdit && <PasteSamples path={path} onSaved={onSaved} />}
      </CardHeader>
      {samples.length > 0 && (
        <ul className="mt-4 divide-y rounded-lg border">
          {samples.map((t) => (
            <li key={t.id} className="flex items-center gap-3 py-1.5 pr-1.5 pl-3">
              <Star aria-hidden className="size-4 shrink-0 text-primary" />
              <button
                onClick={() => onOpen(t.id)}
                className="min-w-0 flex-1 cursor-pointer rounded text-left break-words transition-colors hover:text-primary"
              >
                <span className="mr-2 font-mono text-xs text-muted-foreground">TC-{t.number}</span>
                {t.title}
              </button>
              {canEdit && (
                <Button
                  variant="ghost"
                  size="icon-sm"
                  aria-label={`Stop using TC-${t.number} as a sample`}
                  onClick={() => chooseSamples(path, [t], false, onSaved)}
                >
                  <X />
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
