"use client";

import { FileDown } from "lucide-react";
import type { Chunk } from "@/lib/api";
import { plural } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Details } from "@/components/ui/details";

/** Where a long document is split, with a way to jump to each part. */
export function DocumentParts({
  chunks,
  path,
  onShow,
}: {
  chunks: Chunk[];
  path: string;
  onShow: (chunk: Chunk) => void;
}) {
  return (
    <Details summary={`Split into ${plural(chunks.length, "part")}`} className="mb-6 rounded-xl border bg-muted/40 p-4 text-sm">
      <p className="mt-2 max-w-prose text-muted-foreground">
        This document is long, so it is split between its sections. Each part keeps the titles that it belongs under.
      </p>
      <ol className="mt-3 grid gap-1">
        {chunks.map((c) => (
          <li key={c.chunk_id}>
            <button
              onClick={() => onShow(c)}
              className="flex w-full items-baseline gap-3 rounded-md px-2 py-1.5 text-left transition-colors hover:bg-muted"
            >
              <span className="w-6 shrink-0 text-right text-muted-foreground tabular-nums">{c.number}</span>
              <span className="min-w-0 flex-1 break-words">
                <span className="font-medium">{c.section_title}</span>
                {c.subsection_title && <span className="block text-muted-foreground">{c.subsection_title}</span>}
              </span>
              <span className="shrink-0 text-muted-foreground tabular-nums">
                {c.character_count.toLocaleString()} <span className="max-sm:sr-only">characters</span>
              </span>
            </button>
          </li>
        ))}
      </ol>
      <Button variant="outline" size="sm" className="mt-3" asChild>
        <a href={`/api${path}/chunks?text=true`} download="parts.json">
          <FileDown /> Download the parts
        </a>
      </Button>
    </Details>
  );
}
