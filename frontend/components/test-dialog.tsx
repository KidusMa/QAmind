"use client";

import { useState } from "react";
import { api, CATEGORIES, type Script, type TestCase } from "@/lib/api";
import { FormDialog } from "./form-dialog";
import { Field, Input, Select, Textarea } from "./ui/field";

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
  onSaved: () => Promise<unknown>;
}) {
  const [kind, setKind] = useState<string>(test?.script?.type ?? "manual");
  const [changesData, setChangesData] = useState(test?.changes_data ?? false);

  async function submit(form: FormData) {
    const body = {
      title: form.get("title"),
      category: form.get("category"),
      priority: form.get("priority"),
      preconditions: lines(form.get("preconditions")),
      steps: lines(form.get("steps")),
      test_data: lines(form.get("test_data")).map((line) => {
        const [name, ...value] = line.split(":");
        return { name: name.trim(), value: value.join(":").trim() };
      }),
      expected: form.get("expected"),
      script: readScript(form),
      changes_data: kind !== "manual" && changesData,
    };
    await api(test ? `${path}/${test.id}` : path, test ? "PUT" : "POST", body);
    await onSaved();
  }

  return (
    <FormDialog
      wide
      trigger={trigger}
      title={test ? `Edit TC-${test.number}` : "New test"}
      action={test ? "Save changes" : "Add test"}
      onSubmit={submit}
    >
      <Field label="Title">
        {(id) => <Input id={id} name="title" required maxLength={300} defaultValue={test?.title} />}
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Category">
          {(id) => (
            <Select id={id} name="category" defaultValue={test?.category}>
              {Object.entries(CATEGORIES).map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <Field label="Priority">
          {(id) => (
            <Select id={id} name="priority" defaultValue={test?.priority ?? "medium"}>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </Select>
          )}
        </Field>
      </div>
      <Field label="Preconditions" hint="One per line.">
        {(id) => (
          <Textarea id={id} name="preconditions" rows={2} defaultValue={test?.preconditions.join("\n")} />
        )}
      </Field>
      <Field label="Steps" hint="One per line, for a person to follow.">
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
      <Field label="Expected result">
        {(id) => <Textarea id={id} name="expected" rows={2} defaultValue={test?.expected} />}
      </Field>
      <Field label="Who carries it out">
        {(id) => (
          <Select id={id} name="kind" value={kind} onChange={(e) => setKind(e.target.value)}>
            <option value="manual">A person</option>
            <option value="browser">QAMind, in a browser</option>
            <option value="api">QAMind, with an API request</option>
          </Select>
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
          <details className="text-sm">
            <summary className="cursor-pointer font-medium">Steps you can use</summary>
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
          </details>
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
          <input
            type="checkbox"
            className="mt-0.5 size-4 accent-primary"
            checked={changesData}
            onChange={(e) => setChangesData(e.target.checked)}
          />
          This test creates, changes or deletes data. It runs only when someone asks for that.
        </label>
      )}
    </FormDialog>
  );
}
