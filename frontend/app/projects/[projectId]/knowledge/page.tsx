"use client";

import { Search } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { useProject } from "@/components/project-frame";
import { Button } from "@/components/ui/button";
import { Field, FormError, Input } from "@/components/ui/field";
import { api, messageOf, useApi, type Passage } from "@/lib/api";

type Result = { answer: string | null; passages: Passage[] };

export default function KnowledgePage() {
  const project = useProject();
  const { data: options } = useApi<{ answers: boolean }>(`${project.path}/knowledge/options`);
  const [result, setResult] = useState<Result | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const body = Object.fromEntries(new FormData(event.currentTarget));
    setBusy(true);
    setError("");
    try {
      setResult(
        options?.answers
          ? await api<Result>(`${project.path}/knowledge/ask`, "POST", body)
          : { answer: null, passages: await api<Passage[]>(`${project.path}/knowledge/search`, "POST", body) },
      );
    } catch (e) {
      setError(messageOf(e));
    }
    setBusy(false);
  }

  return (
    <main className="mx-auto w-full max-w-3xl px-4 py-8 sm:px-6">
      <h1 className="text-2xl font-semibold tracking-tight">Knowledge base</h1>
      <p className="mt-1 text-muted-foreground">
        {options?.answers
          ? "Ask about anything in this project's documents. Answers name the passages they rely on."
          : "Search this project's documents by meaning, not only by exact words."}
      </p>
      <form onSubmit={submit} className="mt-6 flex items-end gap-2">
        <div className="flex-1">
          <Field label="Question">
            {(id) => <Input id={id} name="question" required minLength={3} maxLength={1000} />}
          </Field>
        </div>
        <Button disabled={busy || !options}>
          <Search /> {busy ? "Searching…" : options?.answers ? "Ask" : "Search"}
        </Button>
      </form>
      <div className="mt-6" aria-live="polite">
        <FormError>{error}</FormError>
        {result?.answer && <p className="mb-6 text-lg">{result.answer}</p>}
        {result && result.passages.length === 0 && !result.answer && (
          <p className="text-muted-foreground">Nothing matches yet. Add documents to this project first.</p>
        )}
        {!!result?.passages.length && (
          <ol className="divide-y rounded-lg border bg-card">
            {result.passages.map((p) => (
              <li key={`${p.document_id}-${p.start}`} className="px-5 py-4">
                <Link
                  href={`${project.path}/documents/${p.document_id}?start=${p.start}&end=${p.end}`}
                  className="font-medium text-primary hover:underline"
                >
                  {p.document_title}
                </Link>
                <p className="mt-1 line-clamp-4 text-sm whitespace-pre-line">{p.text.replace(/^#+\s+/gm, "").trim()}</p>
              </li>
            ))}
          </ol>
        )}
      </div>
    </main>
  );
}
