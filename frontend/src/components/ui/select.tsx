"use client";

import { Check, ChevronDown } from "lucide-react";
import { Select as Primitive } from "radix-ui";
import { cn } from "@/lib/utils";
import { control } from "./field";

export type Option = { value: string; label: string; hint?: string };
export type OptionGroup = { label: string; options: Option[] };

/** A dropdown for one choice. With `name`, it takes part in forms like a normal field. */
export function Select({
  id,
  options,
  placeholder,
  className,
  onChange,
  "aria-label": ariaLabel,
  ...props
}: {
  id?: string;
  name?: string;
  options: Option[] | OptionGroup[];
  value?: string;
  defaultValue?: string;
  onChange?: (value: string) => void;
  placeholder?: string;
  required?: boolean;
  disabled?: boolean;
  className?: string;
  "aria-label"?: string;
}) {
  return (
    <Primitive.Root onValueChange={onChange} {...props}>
      <Primitive.Trigger
        id={id}
        aria-label={ariaLabel}
        className={cn(
          control,
          "group flex h-10 items-center justify-between gap-2 text-left data-placeholder:text-muted-foreground",
          className,
        )}
      >
        <span className="min-w-0 truncate">
          <Primitive.Value placeholder={placeholder} />
        </span>
        <ChevronDown
          aria-hidden
          className="size-4 shrink-0 text-muted-foreground transition-transform group-data-[state=open]:rotate-180"
        />
      </Primitive.Trigger>
      <Primitive.Portal>
        <Primitive.Content
          position="popper"
          sideOffset={6}
          className="z-50 max-h-(--radix-select-content-available-height) min-w-(--radix-select-trigger-width) max-w-[calc(100vw-2rem)] origin-(--radix-select-content-transform-origin) animate-pop overflow-hidden rounded-xl border bg-raised shadow-overlay"
        >
          <Primitive.Viewport className="max-h-80 p-1">
            {options.map((o) =>
              "options" in o ? (
                <Primitive.Group key={o.label}>
                  <Primitive.Label className="px-2.5 pt-2 pb-1 text-xs font-medium text-muted-foreground">
                    {o.label}
                  </Primitive.Label>
                  {o.options.map((x) => (
                    <Item key={x.value} option={x} />
                  ))}
                </Primitive.Group>
              ) : (
                <Item key={o.value} option={o} />
              ),
            )}
          </Primitive.Viewport>
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}

function Item({ option }: { option: Option }) {
  return (
    <Primitive.Item
      value={option.value}
      className="flex cursor-pointer items-start justify-between gap-4 rounded-md px-2.5 py-2 text-sm outline-none select-none data-highlighted:bg-muted"
    >
      <span className="min-w-0">
        <Primitive.ItemText>{option.label}</Primitive.ItemText>
        {option.hint && <span className="block text-xs text-muted-foreground">{option.hint}</span>}
      </span>
      <Primitive.ItemIndicator className="mt-0.5">
        <Check aria-hidden className="size-4 text-primary" />
      </Primitive.ItemIndicator>
    </Primitive.Item>
  );
}

export const optionsOf = (names: Record<string, string>): Option[] =>
  Object.entries(names).map(([value, label]) => ({ value, label }));
