"use client";

import {
  DndContext,
  DragOverlay,
  KeyboardSensor,
  PointerSensor,
  useDraggable,
  useDroppable,
  useSensor,
  useSensors,
  type DragEndEvent,
} from "@dnd-kit/core";
import { GripVertical } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { toast } from "@/components/ui/toast";
import { api, messageOf, type BugStatus, type BugSummary } from "@/lib/api";
import { cn } from "@/lib/utils";
import { BUG_STATUS, SEVERITY_RANK, SeverityLabel } from "./bug-labels";

const COLUMNS = Object.keys(BUG_STATUS) as BugStatus[];

/** Bugs by status. Dropping one in another column changes its status. The bug's own page has the same as a dropdown. */
export function BugBoard({
  bugs,
  all,
  path,
  canEdit,
  onChanged,
}: {
  bugs: BugSummary[];
  all: BugSummary[];
  path: string;
  canEdit: boolean;
  onChanged: (bugs: BugSummary[]) => Promise<unknown>;
}) {
  const [moving, setMoving] = useState<BugSummary | null>(null);
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    // The arrow keys move by the width of a column.
    useSensor(KeyboardSensor, {
      coordinateGetter: (event, { currentCoordinates: at }) => {
        const by = { ArrowRight: 270, ArrowLeft: -270 }[event.code];
        return by ? { ...at, x: at.x + by } : undefined;
      },
    }),
  );

  async function drop({ active, over }: DragEndEvent) {
    setMoving(null);
    const bug = all.find((b) => b.id === active.id);
    const status = over?.id as BugStatus | undefined;
    if (!bug || !status || bug.status === status) return;
    onChanged(all.map((b) => (b === bug ? { ...b, status } : b))).catch(() => {}); // move it now, save it next
    try {
      await api(`${path}/${bug.id}/status`, "PUT", { status });
      toast.success(`BUG-${bug.number} is now ${BUG_STATUS[status].toLowerCase()}`);
    } catch (e) {
      toast.error(`BUG-${bug.number} stays where it was`, { description: messageOf(e) });
    }
    await onChanged(await api<BugSummary[]>(path));
  }

  return (
    <DndContext
      id="bug-board"
      sensors={sensors}
      onDragStart={({ active }) => setMoving(all.find((b) => b.id === active.id) ?? null)}
      onDragCancel={() => setMoving(null)}
      onDragEnd={drop}
    >
      <div className="-mx-4 flex snap-x scroll-px-4 gap-4 overflow-x-auto px-4 pb-2 sm:-mx-8 sm:scroll-px-8 sm:px-8 xl:mx-0 xl:px-0" tabIndex={0} role="group" aria-label="Bugs by status">
        {COLUMNS.map((status) => (
          <Column key={status} status={status} count={bugs.filter((b) => b.status === status).length}>
            {bugs
              .filter((b) => b.status === status)
              .sort((a, b) => SEVERITY_RANK[a.severity] - SEVERITY_RANK[b.severity])
              .map((b) => (
                <Item key={b.id} bug={b} path={path} canEdit={canEdit} />
              ))}
          </Column>
        ))}
      </div>
      <DragOverlay>
        {moving && (
          <div className="rotate-2 cursor-grabbing rounded-lg border border-primary/40 bg-raised p-3 pl-9 text-sm shadow-overlay">
            <p className="font-medium">{moving.title}</p>
          </div>
        )}
      </DragOverlay>
    </DndContext>
  );
}

function Column({ status, count, children }: { status: BugStatus; count: number; children: React.ReactNode }) {
  const { setNodeRef, isOver } = useDroppable({ id: status });
  return (
    <section
      ref={setNodeRef}
      aria-label={BUG_STATUS[status]}
      className={cn(
        "flex min-h-72 w-64 shrink-0 snap-start flex-col rounded-xl border bg-muted/50 p-2.5 transition-colors xl:w-0 xl:flex-1",
        isOver && "border-primary bg-primary-soft/60",
      )}
    >
      <h2 className="flex items-center justify-between px-1.5 pt-1 pb-3 text-sm font-medium">
        {BUG_STATUS[status]}
        <span className="text-muted-foreground">{count}</span>
      </h2>
      <ul className="grid gap-2">{children}</ul>
    </section>
  );
}

function Item({ bug, path, canEdit }: { bug: BugSummary; path: string; canEdit: boolean }) {
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: bug.id, disabled: !canEdit });
  return (
    <li
      ref={setNodeRef}
      className={cn(
        "flex gap-1 rounded-lg border bg-card p-3 pl-1.5 text-sm shadow-card transition-[box-shadow,opacity] hover:shadow-lift",
        !canEdit && "pl-3",
        isDragging && "opacity-35",
      )}
    >
      {canEdit && (
        <button
          {...attributes}
          {...listeners}
          aria-label={`Move BUG-${bug.number}`}
          className="-my-1 grid w-6 shrink-0 cursor-grab touch-none place-items-center rounded text-muted-foreground hover:bg-muted"
        >
          <GripVertical aria-hidden className="size-4" />
        </button>
      )}
      <div className="min-w-0 flex-1">
        <Link href={`${path}/${bug.id}`} className="font-medium break-words hover:text-primary hover:underline">
          {bug.title}
        </Link>
        <p className="mt-2 flex items-center justify-between gap-2 text-muted-foreground">
          <span className="font-mono text-xs">BUG-{bug.number}</span>
          <SeverityLabel severity={bug.severity} />
        </p>
      </div>
    </li>
  );
}
