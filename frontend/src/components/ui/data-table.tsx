"use client";

import { ArrowDown, ArrowUp, ChevronLeft, ChevronRight, ChevronsUpDown } from "lucide-react";
import { useState } from "react";
import { cn } from "@/lib/utils";
import { Button } from "./button";
import { Checkbox } from "./field";

export type Column<T> = {
  id: string;
  header: string;
  cell: (row: T) => React.ReactNode;
  /** What to sort by. Without it, the column can't be sorted. */
  sort?: (row: T) => string | number;
  /** For example `max-md:hidden`, where the first column says the same in words. */
  className?: string;
};

type Selection = {
  picked: ReadonlySet<string>;
  onPick: (ids: string[], on: boolean) => void;
  nameOf: (id: string) => string;
};

const PAGE = 25;

/** Rows in columns, with sorting, pages and, with `selection`, a checkbox for each row. */
export function DataTable<T extends { id: string }>({
  label,
  rows,
  columns,
  selection,
  actions,
  toolbar,
  onOpen,
  wide,
}: {
  label: string;
  rows: T[];
  columns: Column<T>[];
  selection?: Selection;
  actions?: (row: T) => React.ReactNode;
  toolbar?: React.ReactNode;
  /** Makes the whole row clickable. The first cell still needs a link or button, for keyboards. */
  onOpen?: (row: T) => void;
  /** For many columns of text. From the size of a tablet, the columns scroll sideways if they don't fit. */
  wide?: boolean;
}) {
  const [order, setOrder] = useState<{ id: string; down: boolean } | null>(null);
  const [wanted, setPage] = useState(0);

  const by = columns.find((c) => c.id === order?.id)?.sort;
  const sorted = by
    ? rows.toSorted((a, b) => {
        const [x, y] = [by(a), by(b)];
        const result = typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y));
        return order?.down ? -result : result;
      })
    : rows;
  const pages = Math.max(1, Math.ceil(rows.length / PAGE));
  const page = Math.min(wanted, pages - 1); // a filter can make the list shorter
  const shown = sorted.slice(page * PAGE, (page + 1) * PAGE);

  return (
    <div className="overflow-clip rounded-xl border bg-card shadow-card">
      {toolbar}
      <div className={cn(wide && "overflow-x-auto")}>
      <table className={cn("w-full text-left text-sm", wide && "md:min-w-[76rem]")} aria-label={label}>
        <thead className="border-b bg-muted/50 text-xs text-muted-foreground">
          <tr>
            {selection && (
              <th className="w-0 py-2.5 pr-1 pl-5 font-medium">
                <span className="sr-only">Selected</span>
              </th>
            )}
            {columns.map((c) => {
              const active = order?.id === c.id;
              const Icon = active ? (order.down ? ArrowDown : ArrowUp) : ChevronsUpDown;
              return (
                <th
                  key={c.id}
                  aria-sort={active ? (order.down ? "descending" : "ascending") : undefined}
                  className={cn("px-3 py-2.5 font-medium whitespace-nowrap first:pl-5", c.className)}
                >
                  {c.sort ? (
                    <button
                      className="group/sort inline-flex items-center gap-1 rounded transition-colors hover:text-foreground"
                      onClick={() =>
                        // Up, then down, then back to the order the list came in.
                        setOrder(!active ? { id: c.id, down: false } : order.down ? null : { id: c.id, down: true })
                      }
                    >
                      {c.header}
                      <Icon
                        aria-hidden
                        className={cn("size-3", !active && "opacity-40 group-hover/sort:opacity-100")}
                      />
                    </button>
                  ) : (
                    c.header
                  )}
                </th>
              );
            })}
            {actions && (
              <th className="w-0 py-2.5 pr-4 font-medium">
                <span className="sr-only">Actions</span>
              </th>
            )}
          </tr>
        </thead>
        <tbody className="divide-y">
          {shown.map((row, n) => (
            <tr
              key={row.id}
              style={{ "--i": n } as React.CSSProperties}
              className={cn(
                "group/row animate-fade transition-colors stagger hover:bg-muted/50",
                onOpen && "cursor-pointer",
                selection?.picked.has(row.id) && "bg-primary-soft/50 hover:bg-primary-soft/70",
              )}
              onClick={
                onOpen &&
                ((e) => {
                  // Buttons, links and boxes in the row do their own thing, and so does selecting text.
                  if ((e.target as Element).closest("a,button,input,[role=dialog]") || String(getSelection())) return;
                  if (e.currentTarget.contains(e.target as Node)) onOpen(row);
                })
              }
            >
              {selection && (
                <td className="py-3 pr-1 pl-5 align-top">
                  <Checkbox
                    aria-label={`Select ${selection.nameOf(row.id)}`}
                    className="mt-px block"
                    checked={selection.picked.has(row.id)}
                    onChange={(e) => selection.onPick([row.id], e.target.checked)}
                  />
                </td>
              )}
              {columns.map((c, i) => (
                <td key={c.id} className={cn("px-3 py-3 align-top first:pl-5", i === 0 && !wide && "w-full min-w-0", c.className)}>
                  {c.cell(row)}
                </td>
              ))}
              {actions && <td className="py-1.5 pr-3 text-right whitespace-nowrap">{actions(row)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
      </div>
      {pages > 1 && (
        <nav aria-label={`Pages of ${label}`} className="flex items-center justify-between gap-4 border-t px-5 py-2.5 text-sm">
          <span className="text-muted-foreground" aria-live="polite">
            {page * PAGE + 1}–{Math.min((page + 1) * PAGE, rows.length)} of {rows.length.toLocaleString()}
          </span>
          <span className="flex items-center gap-1">
            <Button variant="ghost" size="icon-sm" aria-label="Previous page" disabled={!page} onClick={() => setPage(page - 1)}>
              <ChevronLeft />
            </Button>
            <span className="px-1 text-muted-foreground">
              {page + 1} / {pages}
            </span>
            <Button variant="ghost" size="icon-sm" aria-label="Next page" disabled={page === pages - 1} onClick={() => setPage(page + 1)}>
              <ChevronRight />
            </Button>
          </span>
        </nav>
      )}
    </div>
  );
}
