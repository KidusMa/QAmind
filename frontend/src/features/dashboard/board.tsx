"use client";

import {
  closestCenter,
  DndContext,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from "@dnd-kit/core";
import { arrayMove, SortableContext, sortableKeyboardCoordinates, useSortable } from "@dnd-kit/sortable";
import { ArrowLeft, ArrowRight, EyeOff, GripVertical, Plus } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Tooltip } from "@/components/ui/tooltip";
import { useStored } from "@/lib/use-stored";
import { cn } from "@/lib/utils";

export type Widget = { id: string; title: string; wide?: boolean; content: React.ReactNode };
type Layout = { order: string[]; hidden: string[] };

const START: Layout = { order: [], hidden: [] };

/** The saved order, plus widgets that did not exist when it was saved. */
function useLayout(key: string, ids: string[]) {
  const [saved, save] = useStored<Layout>(key, START);
  const order = [...saved.order.filter((id) => ids.includes(id)), ...ids.filter((id) => !saved.order.includes(id))];
  return { order, hidden: saved.hidden, save, changed: saved !== START && (saved.hidden.length > 0 || order.some((id, n) => id !== ids[n])) };
}

/** Widgets that people can put in their own order. The order stays in this browser. */
export function Board({ name, widgets, editing }: { name: string; widgets: Widget[]; editing: boolean }) {
  const ids = widgets.map((w) => w.id);
  const { order, hidden, save, changed } = useLayout(name, ids);
  const byId = new Map(widgets.map((w) => [w.id, w]));
  const shown = order.filter((id) => !hidden.includes(id));
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  );

  /** Moves past hidden widgets, so that one press always changes something. */
  function move(id: string, to: string | undefined) {
    if (to && id !== to) save({ hidden, order: arrayMove(order, order.indexOf(id), order.indexOf(to)) });
  }

  return (
    <>
      {editing && (
        <div className="mb-4 flex animate-rise flex-wrap items-center gap-2 rounded-xl border border-dashed border-input bg-card/60 px-4 py-3 text-sm">
          <p className="mr-auto text-muted-foreground">Drag widgets by their handle, or use the arrows. This changes only your view.</p>
          {hidden
            .filter((id) => byId.has(id))
            .map((id) => (
              <Button
                key={id}
                size="sm"
                variant="outline"
                aria-label={`Show ${byId.get(id)!.title}`}
                onClick={() => save({ order, hidden: hidden.filter((x) => x !== id) })}
              >
                <Plus /> {byId.get(id)!.title}
              </Button>
            ))}
          {changed && (
            <Button size="sm" variant="ghost" onClick={() => save(START)}>
              Back to the original
            </Button>
          )}
        </div>
      )}
      <DndContext
        id={name}
        sensors={sensors}
        collisionDetection={closestCenter}
        onDragEnd={({ active, over }: DragEndEvent) => move(String(active.id), over ? String(over.id) : undefined)}
      >
        {/* Widgets have different sizes, so nothing moves until the drop. A line shows where it goes. */}
        <SortableContext items={shown} strategy={() => null}>
          <div className="grid gap-4 lg:grid-cols-2 lg:gap-5">
            {shown.map((id, n) => (
              <Slot
                key={id}
                widget={byId.get(id)!}
                index={n}
                editing={editing}
                onEarlier={n > 0 ? () => move(id, shown[n - 1]) : undefined}
                onLater={n < shown.length - 1 ? () => move(id, shown[n + 1]) : undefined}
                onHide={() => save({ order, hidden: [...hidden, id] })}
              />
            ))}
          </div>
        </SortableContext>
      </DndContext>
    </>
  );
}

function Slot({
  widget,
  index,
  editing,
  onEarlier,
  onLater,
  onHide,
}: {
  widget: Widget;
  index: number;
  editing: boolean;
  onEarlier?: () => void;
  onLater?: () => void;
  onHide: () => void;
}) {
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, isDragging, isOver, activeIndex } = useSortable({
    id: widget.id,
    disabled: !editing,
  });
  const small = "size-8 [&_svg]:size-3.5";
  return (
    <div
      ref={setNodeRef}
      style={{
        transform: isDragging && transform ? `translate3d(${transform.x}px, ${transform.y}px, 0)` : undefined,
        ...({ "--i": index } as React.CSSProperties),
      }}
      className={cn(
        "relative flex min-w-0 flex-col rounded-xl [&>:last-child]:flex-1",
        widget.wide && "lg:col-span-2",
        !editing && "animate-rise stagger",
        editing && "pt-9 outline-1 outline-offset-4 outline-input/50 outline-dashed",
        isDragging && "z-20 opacity-90",
        isOver &&
          !isDragging &&
          (activeIndex > index
            ? "before:absolute before:-top-3 before:h-1 before:w-full before:rounded-full before:bg-primary"
            : "after:absolute after:-bottom-3 after:h-1 after:w-full after:rounded-full after:bg-primary"),
      )}
    >
      {editing && (
        <div className="absolute inset-x-0 top-0 flex items-center">
          <button
            ref={setActivatorNodeRef}
            {...attributes}
            {...listeners}
            aria-label={`Drag ${widget.title}`}
            className="flex h-8 min-w-0 flex-1 cursor-grab touch-none items-center gap-1.5 rounded-md px-1.5 text-left text-xs font-medium text-muted-foreground hover:bg-muted active:cursor-grabbing"
          >
            <GripVertical aria-hidden className="size-4" />
            <span className="truncate">{widget.title}</span>
          </button>
          <Button variant="ghost" size="icon-sm" className={small} disabled={!onEarlier} onClick={onEarlier} aria-label={`Move ${widget.title} earlier`}>
            <ArrowLeft />
          </Button>
          <Button variant="ghost" size="icon-sm" className={small} disabled={!onLater} onClick={onLater} aria-label={`Move ${widget.title} later`}>
            <ArrowRight />
          </Button>
          <Tooltip text="Hide">
            <Button variant="ghost" size="icon-sm" className={small} onClick={onHide} aria-label={`Hide ${widget.title}`}>
              <EyeOff />
            </Button>
          </Tooltip>
        </div>
      )}
      {widget.content}
    </div>
  );
}
