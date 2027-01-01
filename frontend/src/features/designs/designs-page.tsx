"use client";

import { Images, Link2, Palette, Trash2 } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { useProject } from "@/components/layout/project-frame";
import { DesignArt } from "@/components/shared/art";
import { Confirm } from "@/components/shared/confirm";
import { FormDialog } from "@/components/shared/form-dialog";
import { Page, PageHeader } from "@/components/shared/page";
import { Badge, LiveDot } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardHeader, interactive } from "@/components/ui/card";
import { Field, FormError, Input } from "@/components/ui/field";
import { Loading, Skeleton } from "@/components/ui/skeleton";
import { Empty, LoadError, StaleNote } from "@/components/ui/states";
import { toast } from "@/components/ui/toast";
import {
  api,
  isActive,
  messageOf,
  useApi,
  type Design,
  type DesignListed,
  type DesignOptions,
  type Options,
  type Screen,
} from "@/lib/api";
import { ago, cn, plural } from "@/lib/utils";
import { VERDICTS, VERDICT_TONES } from "./design-findings";

const SOURCES = { figma: "Figma", images: "Pictures", file: "Figma file" };

export function DesignsPage() {
  const project = useProject();
  const path = `${project.path}/designs`;
  const { data: options, mutate: reloadOptions } = useApi<DesignOptions>(`${project.path}/design-options`);
  const { data: designs, error, mutate } = useApi<DesignListed[]>(path, {
    refreshInterval: (latest) => (latest?.some((d) => isActive(d.status)) ? 1500 : 0),
  });
  const add = options && project.canEdit && (
    <>
      <AddFromFigma options={options} onChanged={() => Promise.all([mutate(), reloadOptions()])} />
      <AddPictures options={options} onAdded={() => mutate()} />
    </>
  );

  return (
    <Page>
      <PageHeader
        title="Designs"
        description="A review checks accessibility, consistency and missing states before anyone builds the screens."
      >
        {!!designs?.length && add}
      </PageHeader>
      {!designs &&
        (error ? (
          <LoadError error={error} />
        ) : (
          <Loading className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[0, 1, 2].map((n) => (
              <Skeleton key={n} className="h-72 rounded-xl" />
            ))}
          </Loading>
        ))}
      {designs && <StaleNote error={error} />}
      {designs?.length === 0 && (
        <Empty art={<DesignArt />} title="No designs yet" action={add}>
          Import screens from Figma, or add pictures of them. QAMind scores how ready they are to build.
        </Empty>
      )}
      {!!designs?.length && (
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {designs.map((d, n) => (
            <li
              key={d.id}
              className={cn(interactive.className, "group flex animate-rise flex-col overflow-hidden stagger")}
              style={{ "--i": n } as React.CSSProperties}
              onPointerMove={interactive.onPointerMove}
            >
              <Preview path={`${path}/${d.id}`} imports={d.imports} />
              <div className="flex flex-1 items-start gap-2 p-4">
                <div className="min-w-0 flex-1">
                  {d.imports > 0 ? (
                    // The link covers the whole card.
                    <Link href={`${path}/${d.id}`} className="font-medium break-words after:absolute after:inset-0">
                      {d.title}
                    </Link>
                  ) : (
                    <span className="font-medium break-words">{d.title}</span>
                  )}
                  <p className="text-sm text-muted-foreground">
                    {SOURCES[d.source]}, {d.imports > 0 && `${plural(d.screen_count, "screen")}, `}
                    {ago(d.created_at)}
                  </p>
                  {d.error && <p className="mt-1 text-sm text-destructive">{d.error}</p>}
                  <p className="mt-3">
                    {isActive(d.status) ? (
                      <span role="status">
                        <Badge>
                          <LiveDot /> Importing from Figma
                        </Badge>
                      </span>
                    ) : d.score !== null && d.verdict ? (
                      <Badge tone={VERDICT_TONES[d.verdict]}>
                        {VERDICTS[d.verdict]}, {d.score} of 100
                      </Badge>
                    ) : (
                      <Badge>Not reviewed yet</Badge>
                    )}
                  </p>
                </div>
                {project.canEdit && (
                  <span className="relative">
                    <Confirm
                      trigger={
                        <Button variant="ghost" size="icon-sm" aria-label={`Delete ${d.title}`}>
                          <Trash2 />
                        </Button>
                      }
                      title={`Delete “${d.title}”?`}
                      description="This also deletes its reviews. It can't be undone. The file in Figma is not affected."
                      action="Delete design"
                      done="Design deleted"
                      onConfirm={async () => {
                        await api(`${path}/${d.id}`, "DELETE");
                        await mutate();
                      }}
                    />
                  </span>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}
      <div className="mt-8 grid items-start gap-4 lg:grid-cols-2">
        {options && <DesignSystem options={options} onChanged={() => reloadOptions()} />}
        {options?.figma_connected && project.isOwner && (
          <Card className="p-5">
            <CardHeader
              title="Figma"
              description="Connected with an access token. Editors of this project can import every file that token can open."
            />
            <div className="mt-4">
              <Confirm
                trigger={<Button variant="outline">Disconnect Figma</Button>}
                title="Disconnect Figma?"
                description="The access token is deleted. Designs you already imported stay. To use a new token, disconnect and add it again."
                action="Disconnect"
                done="Figma disconnected"
                onConfirm={async () => {
                  await api(`${project.path}/figma-token`, "DELETE");
                  await reloadOptions();
                }}
              />
            </div>
          </Card>
        )}
      </div>
    </Page>
  );
}

/** The first screens of a design, fanned out. */
function Preview({ path, imports }: { path: string; imports: number }) {
  const { data: screens } = useApi<Screen[]>(imports ? `${path}/screens?import=${imports}` : null, {
    revalidateOnFocus: false,
  });
  const pictures = (screens ?? []).filter((s) => s.image).slice(0, 3);
  return (
    <div aria-hidden className="relative flex h-44 justify-center gap-3 overflow-hidden border-b bg-muted px-4 pt-6">
      {pictures.map((s, n) => (
        // eslint-disable-next-line @next/next/no-img-element -- served by the API, behind the session cookie
        <img
          key={s.number}
          src={`/api${path}/images/${s.image}`}
          alt=""
          loading="lazy"
          className={cn(
            "h-56 w-auto max-w-[45%] rounded-lg border bg-card object-cover object-top shadow-lift transition-transform duration-500 group-hover:-translate-y-2",
            n === 1 && "-translate-y-2 group-hover:-translate-y-4",
          )}
        />
      ))}
    </div>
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
      done="Import started"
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
      done="Design added"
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
            className="h-auto py-1.5"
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

  async function change(action: () => Promise<unknown>, done: string) {
    setError("");
    try {
      await action();
      toast.success(done);
    } catch (e) {
      setError(messageOf(e));
    }
    onChanged();
  }

  return (
    <Card className="p-5">
      <CardHeader
        title="Design system"
        description={
          options.tokens_name
            ? `Designs are compared with the ${plural(options.tokens_count, "value")} in ${options.tokens_name}.`
            : "Add your design tokens as a JSON file to have colours, fonts and spacing compared with them."
        }
      />
      {project.canEdit && (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button variant="outline" onClick={() => picker.current?.click()}>
            <Palette /> {options.tokens_name ? "Replace tokens file" : "Add tokens file"}
          </Button>
          {options.tokens_name && (
            <Button variant="ghost" onClick={() => change(() => api(path, "DELETE"), "Design tokens removed")}>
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
              change(() => api(path, "PUT", form), "Design tokens added");
            }}
          />
        </div>
      )}
      <FormError>{error}</FormError>
    </Card>
  );
}
