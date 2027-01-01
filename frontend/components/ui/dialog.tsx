"use client";

import { X } from "lucide-react";
import { Dialog as Primitive } from "radix-ui";
import { cn } from "@/lib/utils";

export const DialogTrigger = Primitive.Trigger;
export const DialogClose = Primitive.Close;
export const Dialog = Primitive.Root;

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
      <Primitive.Overlay className="fixed inset-0 bg-black/50" />
      <Primitive.Content
        className={cn(
          "fixed top-1/2 left-1/2 max-h-[90dvh] w-[calc(100%-2rem)] max-w-lg -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-lg border bg-card p-6",
          wide && "max-w-2xl",
        )}
        {...(description ? {} : { "aria-describedby": undefined })}
      >
        <Primitive.Title className="pr-10 text-lg font-semibold">{title}</Primitive.Title>
        {description && (
          <Primitive.Description className="mt-1 text-sm text-muted-foreground">{description}</Primitive.Description>
        )}
        <div className="mt-5">{children}</div>
        <Primitive.Close className="absolute top-4 right-4 grid size-9 place-items-center rounded-md hover:bg-muted" aria-label="Close">
          <X className="size-4" />
        </Primitive.Close>
      </Primitive.Content>
    </Primitive.Portal>
  );
}
