"use client";

import Link from "next/link";
import { useState } from "react";
import { useProject } from "@/components/layout/project-frame";
import { Confirm } from "@/components/shared/confirm";
import { Button } from "@/components/ui/button";
import { Card, CardHeader } from "@/components/ui/card";
import { Checkbox, Field, FormError, Input } from "@/components/ui/field";
import { optionsOf, Select } from "@/components/ui/select";
import { toast } from "@/components/ui/toast";
import { api, AREAS, messageOf, useApi, type Area, type QualityGates, type TestingPermission } from "@/lib/api";
import { when } from "@/lib/utils";

export function QualityGateSettings() {
  const project = useProject();
  const path = `${project.path}/quality-gates`;
  const { data: gates, mutate } = useApi<QualityGates>(path, { revalidateOnFocus: false });
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!gates) return null;

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const number = (name: string) => Number(form.get(name));
    setError("");
    setBusy(true);
    try {
      const body: QualityGates = {
        required: form.getAll("required") as Area[],
        p95_ms: number("p95_ms"),
        error_rate: number("error_rate"),
        security_severity: form.get("security_severity") as QualityGates["security_severity"],
        accessibility: number("accessibility"),
        coverage: number("coverage"),
        max_age_days: number("max_age_days"),
      };
      await mutate(await api<QualityGates>(path, "PUT", body), { revalidate: false });
      toast.success("Quality gates saved");
    } catch (e) {
      setError(messageOf(e));
    }
    setBusy(false);
  }

  const amount = (name: keyof QualityGates, label: string, min: number, max: number, step = 1) => (
    <Field label={label}>
      {(id) => (
        <Input
          id={id}
          name={name}
          type="number"
          required
          min={min}
          max={max}
          step={step}
          defaultValue={gates[name] as number}
        />
      )}
    </Field>
  );

  return (
    <form onSubmit={submit}>
      <Card id="gates" className="grid gap-5 p-6">
        <CardHeader
          title="Quality gates"
          description="For the sign-off of a release, on top of the two above. The dashboard and build pipelines don’t use them."
        />
        <fieldset>
          <legend className="text-sm font-medium">Required for a release</legend>
          <p className="mt-0.5 text-sm text-muted-foreground">
            If one of these fails, or nobody looked at it, the answer is NO-GO. The others can only add conditions.
          </p>
          <div className="mt-3 grid gap-2 text-sm sm:grid-cols-2">
            {Object.entries(AREAS).map(([area, label]) => (
              <label key={area} className="flex items-start gap-2">
                <Checkbox
                  name="required"
                  value={area}
                  className="mt-0.5"
                  defaultChecked={gates.required.includes(area as Area)}
                />
                {label}
              </label>
            ))}
          </div>
        </fieldset>
        <div className="grid items-end gap-4 sm:grid-cols-2">
          {amount("p95_ms", "95% of the answers within, in ms", 1, 60_000)}
          {amount("error_rate", "Most errors under load, in percent", 0, 100, 0.1)}
          <Field label="No security finding that is">
            {(id) => (
              <Select
                id={id}
                name="security_severity"
                defaultValue={gates.security_severity}
                options={optionsOf({
                  critical: "Critical",
                  high: "High or worse",
                  medium: "Medium or worse",
                  low: "Low or worse",
                })}
              />
            )}
          </Field>
          {amount("accessibility", "Accessibility score of the designs", 0, 100)}
          {amount("coverage", "Requirements with a test, in percent", 0, 100)}
          {amount("max_age_days", "Oldest evidence, in days", 1, 365)}
        </div>
        <FormError>{error}</FormError>
        <Button busy={busy} className="justify-self-start">
          Save quality gates
        </Button>
      </Card>
    </form>
  );
}

export function ActiveTestingSettings() {
  const project = useProject();
  const path = `${project.path}/testing-permission`;
  const { data: permission, mutate } = useApi<TestingPermission>(path);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!permission) return null;
  const addresses = [permission.app_url, permission.api_url].filter(Boolean);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setError("");
    setBusy(true);
    try {
      const body = {
        confirmed: true,
        max_users: Number(form.get("max_users")),
        metrics_url: form.get("metrics_url"),
      };
      await mutate(await api<TestingPermission>(path, "PUT", body), { revalidate: false });
      toast.success("Load tests and security checks are allowed");
    } catch (e) {
      setError(messageOf(e));
    }
    setBusy(false);
  }

  return (
    <form onSubmit={submit}>
      <Card id="active-testing" className="grid gap-5 p-6">
        <CardHeader
          title="Load and security tests"
          description="These send a lot of traffic, and requests that an attacker would try. Allow them only for a test system that is yours."
        />
        {addresses.length === 0 ? (
          <p className="text-sm">
            First set the addresses of your application under{" "}
            <Link href={`${project.path}/runs`} className="text-primary underline underline-offset-4">
              Runs
            </Link>
            .
          </p>
        ) : (
          <>
            <div className="text-sm">
              <p className="font-medium">{permission.allowed ? "Allowed for" : "Not allowed yet for"}</p>
              {addresses.map((a) => (
                <p key={a} className="break-all">
                  {a}
                </p>
              ))}
              <p className="mt-1 text-muted-foreground">
                {permission.allowed && permission.allowed_at
                  ? `By ${permission.allowed_by ?? "a deleted account"}, ${when(permission.allowed_at)}. It ends when someone changes the addresses.`
                  : "It ends by itself when someone changes these addresses."}
              </p>
            </div>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Most users at once" hint="1 to 500. Start low.">
                {(id) => (
                  <Input
                    id={id}
                    name="max_users"
                    type="number"
                    required
                    min={1}
                    max={500}
                    defaultValue={permission.max_users}
                  />
                )}
              </Field>
              <Field label="Address of metrics (optional)" hint="In the Prometheus format, to see processor and memory use.">
                {(id) => (
                  <Input
                    id={id}
                    name="metrics_url"
                    type="url"
                    maxLength={500}
                    placeholder="http://localhost:8000/metrics"
                    defaultValue={permission.metrics_url ?? ""}
                  />
                )}
              </Field>
            </div>
            {!permission.allowed && (
              <label className="flex items-start gap-2 text-sm">
                <Checkbox required className="mt-0.5" />
                This is a test system, and I may put it under load and look for weaknesses in it.
              </label>
            )}
            <FormError>{error}</FormError>
            <div className="flex flex-wrap gap-2">
              <Button busy={busy}>{permission.allowed ? "Save load limits" : "Allow these tests"}</Button>
              {permission.allowed && (
                <Confirm
                  trigger={
                    <Button type="button" variant="outline">
                      End permission
                    </Button>
                  }
                  title="End the permission?"
                  description="Load tests and security checks that are running stop within seconds. Earlier results stay."
                  action="End permission"
                  done="Permission ended"
                  onConfirm={async () => {
                    await api(path, "DELETE");
                    await mutate();
                  }}
                />
              )}
            </div>
          </>
        )}
      </Card>
    </form>
  );
}
