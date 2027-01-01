"use client";

import { useState } from "react";
import { api, CATEGORIES, type Script, type TestCase } from "@/lib/api";
import { FormDialog } from "@/components/shared/form-dialog";
import { Details } from "@/components/ui/details";
import { Checkbox, Field, Input, Textarea } from "@/components/ui/field";
import { optionsOf, Select } from "@/components/ui/select";

const LEVELS = { high: "High", medium: "Medium", low: "Low" };
const KINDS = {
  manual: "A person",
  browser: "QAMind, in a browser",
  api: "QAMind, with an API request",
};

const LINES = `open "/login"
fill field "Email" with "{{username}}"
click button "Sign in"
see heading "Welcome"`;

const API_EXAMPLE = {
  type: "api",
  method: "GET",
  path: "/orders",
  headers: { Authorization: "Bearer {{token}}" },
  expect: { status: [200], max_ms: 2000 },
};

const lines = (value: FormDataEntryValue | null) =>
  String(value ?? "")
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean);

function readScript(form: FormData): Script | null {
  const kind = form.get("kind");
  if (kind === "browser") return { type: "browser", lines: lines(form.get("lines")) };
  if (kind !== "api") return null;
  try {
    return { ...JSON.parse(String(form.get("request"))), type: "api" };
  } catch {
    throw new Error("The request is not valid JSON. Check the commas and quotes.");
  }
}

/** Add a test, or change `test`. */
export function TestDialog({
  path,
  test,
  trigger,
  onSaved,
}: {
  path: string;
  test?: TestCase;
  trigger: React.ReactNode;
  onSaved: (test: TestCase) => Promise<unknown>;
}) {
  const [kind, setKind] = useState<string>(test?.script?.type ?? "manual");
  const [changesData, setChangesData] = useState(test?.changes_data ?? false);

  async function submit(form: FormData) {
    const body = {
      title: form.get("title"),
      description: form.get("description"),
      category: form.get("category"),
      priority: form.get("priority"),
      preconditions: lines(form.get("preconditions")),
      steps: lines(form.get("steps")),
      test_data: lines(form.get("test_data")).map((line) => {
        const [name, ...value] = line.split(":");
        return { name: name.trim(), value: value.join(":").trim() };
      }),
      expected: form.get("expected"),
      actual: form.get("actual"),
      script: readScript(form),
      changes_data: kind !== "manual" && changesData,
    };
    await onSaved(await api<TestCase>(test ? `${path}/${test.id}` : path, test ? "PUT" : "POST", body));
  }

  return (
    <FormDialog
      wide
      trigger={trigger}
      title={test ? `Edit TC-${test.number}` : "New test"}
      action={test ? "Save changes" : "Add test"}
      done={test ? `TC-${test.number} saved` : "Test added"}
      onSubmit={submit}
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Priority">
          {(id) => (
            <Select id={id} name="priority" defaultValue={test?.priority ?? "medium"} options={optionsOf(LEVELS)} />
          )}
        </Field>
        <Field label="Category">
          {(id) => (
            <Select id={id} name="category" defaultValue={test?.category ?? "functional"} options={optionsOf(CATEGORIES)} />
          )}
        </Field>
      </div>
      <Field label="Test Scenario">
        {(id) => <Input id={id} name="title" required maxLength={300} defaultValue={test?.title} />}
      </Field>
      <Field label="Descriptions" hint="What the test covers, and why.">
        {(id) => <Textarea id={id} name="description" rows={2} maxLength={10_000} defaultValue={test?.description} />}
      </Field>
      <Field label="Preconditions" hint="One per line.">
        {(id) => (
          <Textarea id={id} name="preconditions" rows={2} defaultValue={test?.preconditions.join("\n")} />
        )}
      </Field>
      <Field label="Test Steps" hint="One per line, for a person to follow.">
        {(id) => <Textarea id={id} name="steps" rows={4} defaultValue={test?.steps.join("\n")} />}
      </Field>
      <Field label="Test data" hint="One per line, such as Amount: 25">
        {(id) => (
          <Textarea
            id={id}
            name="test_data"
            rows={2}
            defaultValue={test?.test_data.map((d) => `${d.name}: ${d.value}`).join("\n")}
          />
        )}
      </Field>
      <Field label="Expected Result">
        {(id) => <Textarea id={id} name="expected" rows={2} defaultValue={test?.expected} />}
      </Field>
      <Field label="Actual Result" hint="What you saw when you ran it. Leave it empty until then.">
        {(id) => <Textarea id={id} name="actual" rows={2} maxLength={10_000} defaultValue={test?.actual} />}
      </Field>
      <Field label="Who carries it out">
        {(id) => (
          <Select id={id} name="kind" value={kind} onChange={setKind} options={optionsOf(KINDS)} />
        )}
      </Field>
      {kind === "browser" && (
        <>
          <Field label="Browser steps" hint="One per line. Write {{name}} for a variable that is set under Runs.">
            {(id) => (
              <Textarea
                id={id}
                name="lines"
                rows={8}
                required
                spellCheck={false}
                className="font-mono"
                placeholder={LINES}
                defaultValue={test?.script?.type === "browser" ? test.script.lines.join("\n") : ""}
              />
            )}
          </Field>
          <Details summary="Steps you can use" className="text-sm">
            <pre className="mt-2 overflow-x-auto rounded-md bg-muted p-3 font-mono text-xs leading-relaxed">{`open "/path"
size "390x844"
click button "Name"
fill field "Label" with "text"
choose "Option" in field "Label"
check field "Label"
uncheck field "Label"
press "Enter"
see text "Words"
not see text "Words"
address contains "/part"

Besides button, field and text: link, heading, tab, testid, css`}</pre>
          </Details>
        </>
      )}
      {kind === "api" && (
        <Field label="Request" hint="In JSON. Leave status empty to accept every answer below 500.">
          {(id) => (
            <Textarea
              id={id}
              name="request"
              rows={12}
              required
              spellCheck={false}
              className="font-mono"
              defaultValue={JSON.stringify(test?.script?.type === "api" ? test.script : API_EXAMPLE, null, 2)}
            />
          )}
        </Field>
      )}
      {kind !== "manual" && (
        <label className="flex items-start gap-3 text-sm">
          <Checkbox
            className="mt-0.5"
            checked={changesData}
            onChange={(e) => setChangesData(e.target.checked)}
          />
          This test creates, changes or deletes data. It runs only when someone asks for that.
        </label>
      )}
    </FormDialog>
  );
}
