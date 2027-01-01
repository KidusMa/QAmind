"use client";

import { memo, useEffect, useMemo, useRef } from "react";
import type { Side } from "@/components/shared/split-view";
import { cn } from "@/lib/utils";

export type Mark = { id: string; start: number; end: number };

type Piece = { start: number; text: string; ids: string[] };
type Line = { heading: boolean; pieces: Piece[] };

/** Cut the text into lines, and each line wherever a mark starts or ends. */
function layOut(text: string, marks: Mark[]): Line[] {
  const cuts = [...new Set(marks.flatMap((m) => [m.start, m.end]))].sort((a, b) => a - b);
  let next = 0;
  let offset = 0;
  return text.split("\n").map((raw) => {
    const end = offset + raw.length;
    const hashes = /^#{1,6}\s+/.exec(raw)?.[0].length ?? 0;
    const pieces: Piece[] = [];
    let from = offset + hashes;
    while (from < end) {
      while (next < cuts.length && cuts[next] <= from) next++;
      const to = Math.min(end, cuts[next] ?? end);
      const ids = marks.filter((m) => m.start < to && m.end > from).map((m) => m.id);
      pieces.push({ start: from, text: text.slice(from, to), ids });
      from = to;
    }
    offset = end + 1;
    return { heading: hashes > 0, pieces };
  });
}

/** The document, with the passages that findings point at marked in it. */
export const SourceText = memo(function SourceText({
  text,
  marks,
  selected,
  side,
  onSelect,
}: {
  text: string;
  marks: Mark[];
  selected: string | null;
  /** On phones, the text can only scroll while it is the side that shows. */
  side: Side;
  onSelect: (id: string) => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const lines = useMemo(() => layOut(text, marks), [text, marks]);

  useEffect(() => {
    if (selected) box.current?.querySelector("[data-selected]")?.scrollIntoView({ block: "center", behavior: "smooth" });
  }, [selected, side]);

  return (
    <div ref={box} className="max-w-[70ch] text-[0.9375rem] leading-7 break-words whitespace-pre-wrap">
      {lines.map((line, n) => (
        <div key={n} className={cn("min-h-3.5", line.heading && "pt-2 text-base font-semibold")}>
          {line.pieces.map((piece) => {
            if (!piece.ids.length) return <span key={piece.start}>{piece.text}</span>;
            const on = selected !== null && piece.ids.includes(selected);
            return (
              <mark
                key={piece.start}
                data-selected={on || undefined}
                onClick={() => onSelect(piece.ids[0])}
                className={cn(
                  "cursor-pointer rounded-xs bg-marker-soft box-decoration-clone py-0.5 text-inherit transition-colors hover:bg-marker hover:text-marker-ink",
                  on && "bg-marker text-marker-ink",
                )}
              >
                {piece.text}
              </mark>
            );
          })}
        </div>
      ))}
    </div>
  );
});
