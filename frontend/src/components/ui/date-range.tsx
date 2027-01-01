"use client";

import { CalendarDays, ChevronLeft, ChevronRight, X } from "lucide-react";
import dynamic from "next/dynamic";
import { Popover } from "radix-ui";
import { useState } from "react";
import type { DateRange } from "react-day-picker";
import { cn } from "@/lib/utils";
import { Button } from "./button";
import { Skeleton } from "./skeleton";

// Only people who open the calendar download it.
const DayPicker = dynamic(() => import("react-day-picker").then((m) => m.DayPicker), {
  ssr: false,
  loading: () => <Skeleton className="h-72 w-64" />,
});

export type { DateRange };

const daysBack = (days: number): DateRange => {
  const from = new Date();
  from.setHours(0, 0, 0, 0);
  from.setDate(from.getDate() - days);
  return { from, to: new Date() };
};
const PRESETS = [
  { label: "Today", days: 0 },
  { label: "Last 7 days", days: 6 },
  { label: "Last 30 days", days: 29 },
];
const short = (date: Date) => date.toLocaleDateString(undefined, { day: "numeric", month: "short" });

export function inRange(iso: string, range: DateRange | undefined): boolean {
  if (!range?.from) return true;
  const end = new Date(range.to ?? range.from);
  end.setHours(23, 59, 59, 999);
  const date = new Date(iso);
  return date >= range.from && date <= end;
}

const DAY = "size-9 rounded-md text-sm transition-colors hover:bg-muted";

/** Chooses a period, from a few common ones or a calendar. */
export function DateRangePicker({
  value,
  onChange,
  className,
}: {
  value: DateRange | undefined;
  onChange: (range: DateRange | undefined) => void;
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const text = value?.from
    ? value.to && short(value.to) !== short(value.from)
      ? `${short(value.from)} – ${short(value.to)}`
      : short(value.from)
    : "Any date";
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <span className={cn("relative inline-flex", className)}>
        <Popover.Trigger asChild>
          <Button variant="outline" className={cn("flex-1 justify-start font-normal", value?.from && "pr-10")}>
            <CalendarDays className="text-muted-foreground" />
            <span className="sr-only">Period: </span>
            {text}
          </Button>
        </Popover.Trigger>
        {value?.from && (
          <button
            aria-label="Clear the period"
            onClick={() => onChange(undefined)}
            className="absolute top-1/2 right-1.5 grid size-7 -translate-y-1/2 place-items-center rounded-md text-muted-foreground hover:bg-muted"
          >
            <X className="size-3.5" />
          </button>
        )}
      </span>
      <Popover.Portal>
        <Popover.Content
          align="end"
          sideOffset={6}
          collisionPadding={8}
          aria-label="Choose a period"
          className="z-50 flex origin-(--radix-popover-content-transform-origin) animate-pop flex-col rounded-xl border bg-raised shadow-overlay sm:flex-row"
        >
          <div className="flex gap-1 border-b p-2 sm:flex-col sm:border-r sm:border-b-0">
            {PRESETS.map((p) => (
              <Button
                key={p.label}
                variant="ghost"
                size="sm"
                className="justify-start font-normal"
                onClick={() => {
                  onChange(daysBack(p.days));
                  setOpen(false);
                }}
              >
                {p.label}
              </Button>
            ))}
          </div>
          <DayPicker
            mode="range"
            selected={value}
            onSelect={onChange}
            disabled={{ after: new Date() }}
            defaultMonth={value?.from}
            className="p-3"
            labels={{
              // The number as it is on the button, so that people who speak to their computer can say it.
              labelDayButton: (date, { today, selected }) =>
                `${date.toLocaleDateString("en", { dateStyle: "full" })}${today ? ", today" : ""}${selected ? ", selected" : ""}`,
            }}
            classNames={{
              months: "relative",
              month_caption: "flex h-9 items-center px-2 text-sm font-semibold",
              nav: "absolute top-0 right-0 flex gap-1",
              button_previous: "grid size-9 place-items-center rounded-md hover:bg-muted",
              button_next: "grid size-9 place-items-center rounded-md hover:bg-muted disabled:opacity-40",
              month_grid: "mt-1 border-collapse",
              weekday: "size-9 text-xs font-medium text-muted-foreground",
              day: "p-0 text-center",
              day_button: DAY,
              today: "font-semibold text-primary",
              outside: "text-muted-foreground opacity-50",
              disabled: "pointer-events-none opacity-40",
              range_middle: "bg-primary-soft",
              range_start: "rounded-l-md bg-primary-soft [&>button]:bg-primary [&>button]:text-primary-foreground",
              range_end: "rounded-r-md bg-primary-soft [&>button]:bg-primary [&>button]:text-primary-foreground",
            }}
            components={{
              Chevron: ({ orientation }) =>
                orientation === "left" ? <ChevronLeft className="size-4" /> : <ChevronRight className="size-4" />,
            }}
          />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
