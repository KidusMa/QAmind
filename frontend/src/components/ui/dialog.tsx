"use client";

import { X } from "lucide-react";
import { Dialog as Primitive } from "radix-ui";
import { cn } from "@/lib/utils";

export const DialogTrigger = Primitive.Trigger;
export const DialogClose = Primitive.Close;
export const Dialog = Primitive.Root;

const OVERLAY =
  "fixed inset-0 z-50 bg-[#06141799] backdrop-blur-[3px] data-[state=closed]:animate-fade-out data-[state=open]:animate-fade";

function CloseButton() {
  return (
    <Primitive.Close
      className="absolute top-3.5 right-3.5 grid size-9 place-items-center rounded-lg text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
      aria-label="Close"
    >
      <X className="size-4" />
    </Primitive.Close>
  );
}

/** A modal in the middle of the screen. On phones it sits at the bottom, within reach of the thumb. */
export function DialogContent({
  title,
  description,
  wide,
  children,
}: {
  title: string;
  description?: string;
  wide?: boolean;
  children: React.ReactNode;
}) {
  return (
    <Primitive.Portal>
      <Primitive.Overlay className={OVERLAY} />
      <div className="pointer-events-none fixed inset-0 z-50 flex items-end justify-center sm:items-center sm:p-4">
        <Primitive.Content
          className={cn(
            "pointer-events-auto relative flex max-h-[92dvh] w-full max-w-lg flex-col rounded-t-2xl border bg-raised shadow-overlay data-[state=closed]:animate-fade-out data-[state=open]:animate-dialog sm:max-h-[88dvh] sm:rounded-2xl",
            wide && "max-w-2xl",
          )}
          {...(description ? {} : { "aria-describedby": undefined })}
        >
          <div className="px-6 pt-5 pb-1">
            <Primitive.Title className="pr-10 text-lg font-semibold tracking-tight">{title}</Primitive.Title>
            {description && (
              <Primitive.Description className="mt-1 text-sm text-muted-foreground">{description}</Primitive.Description>
            )}
          </div>
          <div className="min-h-0 overflow-y-auto px-6 pt-4 pb-6">{children}</div>
          <CloseButton />
        </Primitive.Content>
      </div>
    </Primitive.Portal>
  );
}

/** A drawer that slides in from the side, for details that belong to the page behind it. */
export function Drawer({
  open,
  onOpenChange,
  title,
  description,
  actions,
  children,
  side = "right",
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  children: React.ReactNode;
  side?: "left" | "right";
}) {
  return (
    <Primitive.Root open={open} onOpenChange={onOpenChange}>
      <Primitive.Portal>
        <Primitive.Overlay className={OVERLAY} />
        <Primitive.Content
          aria-describedby={undefined}
          className={cn(
            "fixed inset-y-0 z-50 flex w-full flex-col bg-raised shadow-overlay",
            side === "right"
              ? "right-0 max-w-xl border-l data-[state=closed]:animate-sheet-out data-[state=open]:animate-sheet"
              : "left-0 max-w-72 border-r data-[state=closed]:animate-sheet-left-out data-[state=open]:animate-sheet-left",
          )}
        >
          <div className={cn("border-b px-6 py-5", side === "left" && "sr-only")}>
            <Primitive.Title className="pr-10 text-lg font-semibold tracking-tight break-words">{title}</Primitive.Title>
            {description && <div className="mt-1.5 text-sm text-muted-foreground">{description}</div>}
            {actions && <div className="mt-4 flex flex-wrap gap-2">{actions}</div>}
          </div>
          <div className={cn("min-h-0 flex-1 overflow-y-auto", side === "right" && "px-6 py-5")}>{children}</div>
          <CloseButton />
        </Primitive.Content>
      </Primitive.Portal>
    </Primitive.Root>
  );
}
