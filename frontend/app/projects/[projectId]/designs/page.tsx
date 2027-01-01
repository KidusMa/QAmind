"use client";

import { Images, Link2, Palette, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { Confirm } from "@/components/confirm";
import { VERDICTS } from "@/components/design-findings";
import { FormDialog } from "@/components/form-dialog";
import { useProject } from "@/components/project-frame";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input } from "@/components/ui/field";
import {
  api,
  isActive,
  messageOf,
  useApi,
  type Design,
  type DesignListed,
  type DesignOptions,
  type Options,
} from "@/lib/api";
import { plural, when } from "@/lib/utils";

const SOURCES = { figma: "Figma", images: "Pictures", file: "Figma file" };

export default function DesignsPage() {
  const project = useProject();
  const path = `${project.path}/designs`;
  const { data: options, mutate: reloadOptions } = useApi<DesignOptions>(`${project.path}/design-options`);
  const { data: designs, error, mutate } = useApi<DesignListed[]>(path, {
    refreshInterval: (latest) => (latest?.some((d) => isActive(d.status)) ? 1500 : 0),
  });

  return (
    <main className="mx-auto w-full max-w-5xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight">Designs</h1>
      <p className="mt-1 max-w-prose text-muted-foreground">
        A review checks accessibility, consistency and missing states before anyone builds the screens.
      </p>
      {options && project.canEdit && (
        <div className="mt-6 flex flex-wrap gap-3">
          <AddFromFigma options={options} onChanged={() => Promise.all([mutate(), reloadOptions()])} />
          <AddPictures options={options} onAdded={() => mutate()} />
        </div>
      )}
      <FormError>{error?.message}</FormError>
      {designs?.length === 0 && <p className="mt-6 text-muted-foreground">No designs yet.</p>}
      {!!designs?.length && (
        <ul className="mt-6 divide-y rounded-lg border bg-card">
          {designs.map((d) => (
            <li key={d.id} className="flex items-center gap-3 px-5 py-3">
              <div className="min-w-0 flex-1">
                {d.imports > 0 ? (
                  <Link href={`${path}/${d.id}`} className="font-medium break-words text-primary hover:underline">
                    {d.title}
                  </Link>
                ) : (
                  <span className="font-medium break-words">{d.title}</span>
                )}
                <p className="text-sm text-muted-foreground">
                  {SOURCES[d.source]}, {d.imports > 0 && `${plural(d.screen_count, "screen")}, `}added {when(d.created_at)}
                </p>
                {d.error && <p className="text-sm text-destructive">{d.error}</p>}
                {isActive(d.status) && (
                  <p role="status" className="text-sm">
                    Importing from Figma…
                  </p>
                )}
              </div>
              {d.score !== null && d.verdict && (
                <p className="text-right text-sm">
                  <span className="font-semibold tabular-nums">{d.score}</span>
                  <span className="text-muted-foreground"> / 100</span>
                  <span className="block text-muted-foreground">{VERDICTS[d.verdict]}</span>
                </p>
              )}
              {project.canEdit && (
                <Confirm
                  trigger={
                    <Button variant="ghost" size="icon" aria-label={`Delete ${d.title}`}>
                      <Trash2 />
                    </Button>
                  }
                  title={`Delete “${d.title}”?`}
                  description="This also deletes its reviews. It can't be undone. The file in Figma is not affected."
                  action="Delete design"
                  onConfirm={async () => {
                    await api(`${path}/${d.id}`, "DELETE");
                    await mutate();
                  }}
                />
              )}
            </li>
          ))}
        </ul>
      )}
      {options && <DesignSystem options={options} onChanged={() => reloadOptions()} />}
      {options?.figma_connected && project.isOwner && (
        <section className="mt-8">
          <h2 className="text-lg font-semibold">Figma</h2>
          <p className="mt-1 mb-3 max-w-prose text-sm text-muted-foreground">
            Connected with an access token. Editors of this project can import every file that token can open.
          </p>
          <Confirm
            trigger={<Button variant="outline">Disconnect Figma</Button>}
            title="Disconnect Figma?"
            description="The access token is deleted. Designs you already imported stay. To use a new token, disconnect and add it again."
            action="Disconnect"
            onConfirm={async () => {
              await api(`${project.path}/figma-token`, "DELETE");
              await reloadOptions();
            }}
          />
        </section>
      )}
    </main>
  );
}

function AddFromFigma({ options, onChanged }: { options: DesignOptions; onChanged: () => Promise<unknown> }) {
  const project = useProject();
  const needsToken = !options.figma_connected;
  if (needsToken && !project.isOwner) {
    return (
      <p className="w-full text-sm text-muted-foreground">
        To import from Figma, ask an owner of this project to connect it. You can add pictures now.
      </p>
    );
  }

  async function submit(form: FormData) {
    if (needsToken) {
      await api(`${project.path}/figma-token`, "PUT", { token: form.get("token") });
      await onChanged();
    }
    await api<Design>(`${project.path}/designs/figma`, "POST", { title: form.get("title"), url: form.get("url") });
    await onChanged();
  }

  return (
    <FormDialog
      trigger={
        <Button>
          <Link2 /> Import from Figma
        </Button>
      }
      title="Import from Figma"
      description="Figma limits how often a file can be read, so QAMind keeps a copy and reads it again only when you ask."
      action="Import design"
      onSubmit={submit}
    >
      <Field label="Title">{(id) => <Input id={id} name="title" required maxLength={200} />}</Field>
      <Field label="Link" hint="Copy it from Figma with a page, section or frame selected. Up to 40 screens.">
        {(id) => <Input id={id} name="url" type="url" required placeholder="https://www.figma.com/design/…" />}
      </Field>
      {needsToken && (
        <Field
          label="Figma access token"
          hint="Needed once. In Figma, open Settings, then Security, and create a personal access token that can read file content. It is stored encrypted."
        >
          {(id) => <Input id={id} name="token" type="password" required minLength={10} autoComplete="off" />}
        </Field>
      )}
    </FormDialog>
  );
}

function AddPictures({ options, onAdded }: { options: DesignOptions; onAdded: () => void }) {
  const project = useProject();
  const limit = useApi<Options>("/auth/options").data?.max_upload_mb;

  async function submit(form: FormData) {
    const files = form.getAll("files") as File[];
    const large = files.find((f) => limit && f.size > limit * 1024 * 1024);
    if (large) throw new Error(`${large.name} is larger than ${limit} MB.`);
    // The web server passes on at most 100 MB in one request.
    if (files.reduce((sum, f) => sum + f.size, 0) > 95 * 1024 * 1024) {
      throw new Error("Together these files are larger than 95 MB. Add them as two designs.");
    }
    await api(`${project.path}/designs`, "POST", form);
    onAdded();
  }

  return (
    <FormDialog
      trigger={
        <Button variant="outline">
          <Images /> Add pictures
        </Button>
      }
      title="Add pictures of screens"
      description={
        options.ai_model
          ? "Add one PNG, JPEG or WebP per screen. An import from Figma gives exact measurements, pictures only estimates."
          : "Reviewing pictures alone needs an AI model, and this server has none yet. You can include the JSON of a Figma file."
      }
      action="Add design"
      onSubmit={submit}
    >
      <Field label="Title">{(id) => <Input id={id} name="title" required maxLength={200} />}</Field>
      <Field
        label="Files"
        hint="Name each picture after its screen. If you also have the file's JSON from the Figma API, add it here to get measurements."
      >
        {(id) => (
          <Input
            id={id}
            name="files"
            type="file"
            multiple
            required
            accept=".png,.jpg,.jpeg,.webp,.json"
            className="h-auto py-2"
          />
        )}
      </Field>
    </FormDialog>
  );
}

function DesignSystem({ options, onChanged }: { options: DesignOptions; onChanged: () => void }) {
  const project = useProject();
  const picker = useRef<HTMLInputElement>(null);
  const [error, setError] = useState("");
  const path = `${project.path}/design-tokens`;

  async function change(action: () => Promise<unknown>) {
    setError("");
    try {
      await action();
    } catch (e) {
      setError(messageOf(e));
    }
    onChanged();
  }

  return (
    <section className="mt-10">
      <h2 className="text-lg font-semibold">Design system</h2>
      <p className="mt-1 max-w-prose text-sm text-muted-foreground">
        {options.tokens_name
          ? `Designs are compared with the ${plural(options.tokens_count, "value")} in ${options.tokens_name}.`
          : "Add your design tokens as a JSON file to have colours, fonts and spacing compared with them."}
      </p>
      {project.canEdit && (
        <div className="mt-3 flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => picker.current?.click()}>
            <Palette /> {options.tokens_name ? "Replace tokens file" : "Add tokens file"}
          </Button>
          {options.tokens_name && (
            <Button variant="ghost" onClick={() => change(() => api(path, "DELETE"))}>
              Remove
            </Button>
          )}
          <input
            ref={picker}
            type="file"
            hidden
            accept=".json"
            aria-label="Design tokens file"
            onChange={(e) => {
              const form = new FormData();
              if (e.target.files?.[0]) form.set("file", e.target.files[0]);
              e.target.value = "";
              change(() => api(path, "PUT", form));
            }}
          />
        </div>
      )}
      <FormError>{error}</FormError>
    </section>
  );
}
