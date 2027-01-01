"use client";

import { ArrowRight, BookOpenText, Search, Sparkles } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useProject } from "@/components/layout/project-frame";
import { DocumentArt } from "@/components/shared/art";
import { Page, PageHeader } from "@/components/shared/page";
import { Button } from "@/components/ui/button";
import { Card, interactive } from "@/components/ui/card";
import { Field, FormError, Input } from "@/components/ui/field";
import { Loading, Skeleton } from "@/components/ui/skeleton";
import { Empty } from "@/components/ui/states";
import { api, useApi, type ApiError, type Passage } from "@/lib/api";
import { cn } from "@/lib/utils";
import useSWR from "swr";

type Result = { answer: string | null; passages: Passage[] };

/** The question is part of the address, so an answer can be shared, and Back returns to the one before. */
export function KnowledgePage({ asked }: { asked: string }) {
  const project = useProject();
  const router = useRouter();
  const { data: options } = useApi<{ answers: boolean }>(`${project.path}/knowledge/options`);
  const answers = options?.answers;
  const {
    data: result,
    error,
    isValidating: busy,
  } = useSWR<Result, ApiError>(
    asked && options ? [`${project.path}/knowledge`, asked, answers] : null,
    async () =>
      answers
        ? api<Result>(`${project.path}/knowledge/ask`, "POST", { question: asked })
        : { answer: null, passages: await api<Passage[]>(`${project.path}/knowledge/search`, "POST", { question: asked }) },
    // An answer can cost money, so it is asked for once.
    { revalidateOnFocus: false, revalidateOnReconnect: false, revalidateIfStale: false, shouldRetryOnError: false },
  );

  function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const question = String(new FormData(event.currentTarget).get("question")).trim();
    router.push(`${project.path}/knowledge?q=${encodeURIComponent(question)}`);
  }

  return (
    <Page narrow>
      <PageHeader
        title="Knowledge base"
        description={
          answers
            ? "Ask about anything in this project's documents. Answers name the passages they rely on."
            : "Search this project's documents by meaning, not only by exact words."
        }
      />
      <Card className="relative isolate overflow-hidden p-5">
        <span
          aria-hidden
          className="absolute -top-32 right-0 -z-10 size-72 animate-drift rounded-full bg-[radial-gradient(circle,var(--glow-2),transparent_65%)] opacity-(--glow-strength) blur-3xl"
        />
        <form onSubmit={submit} className="flex items-end gap-2 max-sm:flex-col max-sm:items-stretch">
          <div className="flex-1">
            <Field label="Question">
              {(id) => (
                <Input
                  id={id}
                  name="question"
                  data-page-search
                  required
                  minLength={3}
                  maxLength={1000}
                  defaultValue={asked}
                  placeholder="Such as: What happens above the daily limit?"
                  className="h-11"
                />
              )}
            </Field>
          </div>
          <Button className="h-11" busy={busy} disabled={!options}>
            {!busy && <Search />} {answers ? "Ask" : "Search"}
          </Button>
        </form>
      </Card>
      <div className="mt-6" aria-live="polite">
        <FormError>{error?.message}</FormError>
        {busy && !result && (
          <Loading className="grid gap-3">
            <Skeleton className="h-24 rounded-xl" />
            <Skeleton className="h-24 rounded-xl" />
            <Skeleton className="h-24 rounded-xl" />
          </Loading>
        )}
        {!asked && (
          <Empty art={<DocumentArt />} title="Ask your documents">
            QAMind finds the passages that answer a question, even when they use other words.
          </Empty>
        )}
        {result?.answer && (
          <Card className="mb-6 animate-rise p-5">
            <h2 className="flex items-center gap-2 text-sm font-medium text-muted-foreground">
              <Sparkles aria-hidden className="size-4 text-primary" /> Answer
            </h2>
            <p className="mt-2 text-lg leading-8 whitespace-pre-line">{result.answer}</p>
          </Card>
        )}
        {result && result.passages.length === 0 && !result.answer && (
          <Empty title="Nothing matches yet">
            Add documents to this project first, or ask it differently.
          </Empty>
        )}
        {!!result?.passages.length && (
          <>
            <h2 className="mb-3 text-sm font-medium text-muted-foreground">Passages</h2>
            <ol className="grid gap-3">
              {result.passages.map((p, n) => (
                <li
                  key={`${p.document_id}-${p.start}`}
                  className={cn(interactive.className, "group animate-rise p-5 stagger")}
                  onPointerMove={interactive.onPointerMove}
                  style={{ "--i": n } as React.CSSProperties}
                >
                  <div className="flex items-center gap-2">
                    <BookOpenText aria-hidden className="size-4 text-muted-foreground" />
                    <Link
                      href={`${project.path}/documents/${p.document_id}?start=${p.start}&end=${p.end}`}
                      className="font-medium after:absolute after:inset-0"
                    >
                      {p.document_title}
                    </Link>
                    <ArrowRight
                      aria-hidden
                      className="ml-auto size-4 -translate-x-1 text-muted-foreground opacity-0 transition group-hover:translate-x-0 group-hover:opacity-100"
                    />
                  </div>
                  <p className="mt-2 line-clamp-4 text-sm whitespace-pre-line text-muted-foreground">
                    {p.text.replace(/^#+\s+/gm, "").trim()}
                  </p>
                </li>
              ))}
            </ol>
          </>
        )}
      </div>
    </Page>
  );
}
