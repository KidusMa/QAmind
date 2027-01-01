"use client";

import type { AuditEvent } from "@/lib/api";
import { ago, when } from "@/lib/utils";
import { doneOf, iconOf, whoOf } from "./actions";

/** Events along a line, newest first. */
export function Timeline({ events, relative }: { events: AuditEvent[]; relative?: boolean }) {
  return (
    <ol className="relative">
      <span aria-hidden className="absolute top-3 bottom-5 left-4 w-px bg-border" />
      {events.map((e, n) => {
        const Icon = iconOf(e);
        return (
          <li
            key={e.id}
            className="relative flex animate-rise gap-3 pb-4 text-sm stagger last:pb-0"
            style={{ "--i": n } as React.CSSProperties}
          >
            <span className="grid size-8 shrink-0 place-items-center rounded-full border bg-card text-muted-foreground">
              <Icon aria-hidden className="size-4" />
            </span>
            <div className="flex min-w-0 flex-1 flex-wrap items-baseline justify-between gap-x-4 pt-1.5">
              <p className="min-w-0 break-words">
                <span className="font-medium">{whoOf(e)}</span>{" "}
                <span className="text-muted-foreground">{doneOf(e)}</span> {e.target}
              </p>
              <time dateTime={e.created_at} title={when(e.created_at)} className="text-xs text-muted-foreground" suppressHydrationWarning>
                {relative
                  ? ago(e.created_at)
                  : new Date(e.created_at).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}
              </time>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
