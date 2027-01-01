"use client";

import { ThumbsDown, ThumbsUp } from "lucide-react";
import { useState } from "react";
import { api, messageOf, useApi, type Feedback, type Judged } from "@/lib/api";
import { cn } from "@/lib/utils";
import { useProject } from "../layout/project-frame";
import { Button } from "../ui/button";
import { FormError, Input } from "../ui/field";

const same = (text: string) => text.trim().toLowerCase().split(/\s+/).join(" ");

/** Lets people say whether an agent was right. The agent reads it before its next answer. */
export function Judge({
  agent,
  subject,
  question = "Useful?",
  answers = ["Right", "Wrong"],
}: {
  agent: Judged;
  subject: string;
  question?: string;
  answers?: [right: string, wrong: string];
}) {
  const project = useProject();
  const path = `${project.path}/feedback`;
  const { data, mutate } = useApi<Feedback[]>(path, { revalidateOnFocus: false });
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState("");
  const text = subject.slice(0, 2000);
  const given = data?.find((f) => f.agent === agent && same(f.subject) === same(text));
  if (!data || (!project.canEdit && !given)) return null;

  async function change(action: Promise<unknown>) {
    setError("");
    try {
      await action;
    } catch (e) {
      setError(messageOf(e));
    }
    await mutate();
  }

  const say = (right: boolean, note = "") => change(api(path, "PUT", { agent, subject: text, right, note }));

  function choose(right: boolean) {
    if (given?.right === right) {
      setAsking(false);
      return change(api(`${path}/${given.id}`, "DELETE"));
    }
    setAsking(!right);
    return say(right);
  }

  return (
    <div className="mt-2 text-sm">
      <div role="group" aria-label={question} className="flex flex-wrap items-center gap-1">
        <span className="mr-1 text-muted-foreground">{question}</span>
        {([true, false] as const).map((right) => {
          const Icon = right ? ThumbsUp : ThumbsDown;
          const on = given?.right === right;
          return (
            <button
              key={String(right)}
              aria-pressed={on}
              disabled={!project.canEdit}
              onClick={() => choose(right)}
              className={cn(
                "inline-flex min-h-8 items-center gap-1.5 rounded-full border border-transparent px-2.5 text-muted-foreground transition-[background-color,color,transform] hover:bg-muted active:scale-95",
                on && (right ? "bg-primary-soft font-medium text-primary" : "bg-destructive-soft font-medium text-destructive"),
              )}
            >
              <Icon aria-hidden className="size-3.5" />
              {answers[right ? 0 : 1]}
            </button>
          );
        })}
      </div>
      {given?.note && !asking && <p className="mt-1 max-w-prose text-muted-foreground">Your team’s note: {given.note}</p>}
      {asking && given?.right === false && (
        <form
          className="mt-1 flex max-w-prose flex-wrap gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            const note = String(new FormData(e.currentTarget).get("note")).trim();
            setAsking(false);
            if (note) say(false, note);
          }}
        >
          <Input
            name="note"
            autoFocus
            maxLength={2000}
            aria-label="Why it is wrong"
            placeholder="Why? The AI model reads this next time."
            className="h-9 min-w-52 flex-1"
          />
          <Button size="sm" variant="outline">
            Save reason
          </Button>
        </form>
      )}
      <FormError>{error}</FormError>
    </div>
  );
}
