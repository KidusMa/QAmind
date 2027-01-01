"use client";

import { X } from "lucide-react";
import { useState } from "react";
import { Details } from "@/components/ui/details";
import { api, messageOf, useApi, type Feedback } from "@/lib/api";
import { useProject } from "@/components/layout/project-frame";
import { FormError } from "@/components/ui/field";

/** What the agents get to read about their earlier work. */
export function Lessons() {
  const project = useProject();
  const path = `${project.path}/feedback`;
  const { data, mutate } = useApi<Feedback[]>(path);
  const [error, setError] = useState("");
  if (!data?.length) return null;

  async function forget(id: string) {
    setError("");
    try {
      await api(`${path}/${id}`, "DELETE");
    } catch (e) {
      setError(messageOf(e));
    }
    await mutate();
  }

  return (
    <Details summary={`What the agents learned from you (${data.length})`} className="mt-4 border-t pt-3 text-sm">
      <p className="mt-2 max-w-prose text-sm text-muted-foreground">
        The AI model reads the latest 30 before its next answer in this project. Remove what is no longer true.
      </p>
      <FormError>{error}</FormError>
      <ul className="mt-2 divide-y">
        {data.map((f) => (
          <li key={f.id} className="flex items-start gap-3 py-2 text-sm">
            <div className="min-w-0 flex-1 break-words">
              <span className="font-medium">{f.right === null ? "Corrected" : f.right ? "Right" : "Wrong"}: </span>
              {f.subject}
              {f.note && <span className="block text-muted-foreground">{f.note}</span>}
            </div>
            {project.canEdit && (
              <button
                aria-label={`Remove: ${f.subject.slice(0, 80)}`}
                className="grid size-8 shrink-0 place-items-center rounded-md text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
                onClick={() => forget(f.id)}
              >
                <X className="size-4" />
              </button>
            )}
          </li>
        ))}
      </ul>
    </Details>
  );
}
