"use client";

import { Tooltip as Primitive } from "radix-ui";
import { Kbd } from "./kbd";

export function TooltipProvider({ children }: { children: React.ReactNode }) {
  return (
    <Primitive.Provider delayDuration={350} skipDelayDuration={150}>
      {children}
    </Primitive.Provider>
  );
}

/** Names or explains `children`, which must be a single element. */
export function Tooltip({
  text,
  keys,
  side = "top",
  disabled,
  children,
}: {
  text: React.ReactNode;
  keys?: string[];
  side?: "top" | "right" | "bottom" | "left";
  disabled?: boolean;
  children: React.ReactNode;
}) {
  return (
    <Primitive.Root open={disabled ? false : undefined}>
      <Primitive.Trigger asChild>{children}</Primitive.Trigger>
      <Primitive.Portal>
        <Primitive.Content
          side={side}
          sideOffset={6}
          collisionPadding={8}
          className="z-60 flex max-w-72 origin-(--radix-tooltip-content-transform-origin) animate-pop items-center gap-2 rounded-lg border bg-raised px-2.5 py-1.5 text-xs text-foreground shadow-lift"
        >
          {text}
          {keys && <Kbd keys={keys} />}
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}
