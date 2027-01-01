"use client";

import { RotateCcw, Unplug } from "lucide-react";
import { useSWRConfig } from "swr";
import type { ApiError } from "@/lib/api";
import { cn } from "@/lib/utils";
import { Button } from "./button";

/** What a page shows before there is anything on it: what belongs here, and how to start. */
export function Empty({
  art,
  title,
  children,
  action,
  className,
}: {
  art?: React.ReactNode;
  title: string;
  children?: React.ReactNode;
  action?: React.ReactNode;
  className?: string;
}) {
  return (
    <div
      className={cn(
        "flex animate-rise flex-col items-center rounded-xl border border-dashed border-input/60 bg-card/50 px-6 py-12 text-center",
        className,
      )}
    >
      {art && (
        <div aria-hidden className="mb-5">
          {art}
        </div>
      )}
      <h2 className="text-lg font-semibold tracking-tight">{title}</h2>
      {children && <div className="mt-1.5 max-w-md text-sm text-balance text-muted-foreground">{children}</div>}
      {action && <div className="mt-5 flex flex-wrap justify-center gap-3">{action}</div>}
    </div>
  );
}

/** Says that loading failed, and offers to try again. */
export function LoadError({ error, className }: { error: ApiError | undefined; className?: string }) {
  const { mutate } = useSWRConfig();
  if (!error) return null;
  const missing = error.status === 404 || error.status === 422;
  return (
    <div
      role="alert"
      className={cn(
        "flex animate-rise flex-col items-center rounded-xl border bg-card px-6 py-12 text-center shadow-card",
        className,
      )}
    >
      <span className="mb-4 grid size-12 place-items-center rounded-2xl bg-destructive-soft text-destructive">
        <Unplug aria-hidden className="size-5" />
      </span>
      <p className="text-lg font-semibold tracking-tight">{missing ? "This isn’t here" : "This didn’t load"}</p>
      <p className="mt-1 max-w-md text-sm text-muted-foreground">
        {missing ? "It may have been deleted, or the address is wrong." : error.message}
      </p>
      {!missing && (
        <Button variant="outline" className="mt-5" onClick={() => mutate(() => true)}>
          <RotateCcw /> Try again
        </Button>
      )}
    </div>
  );
}

/** Failing in the background: what is on the page stays, with a note that it may be old. */
export function StaleNote({ error }: { error: ApiError | undefined }) {
  if (!error) return null;
  return (
    <p role="status" className="mb-4 rounded-lg bg-medium-soft px-3 py-2 text-sm text-medium">
      The latest state could not be loaded, so this may be out of date. {error.message}
    </p>
  );
}
