"use client";

import { Toaster as Sonner } from "sonner";

export { toast } from "sonner";

export function Toaster() {
  return (
    <Sonner
      position="bottom-right"
      gap={10}
      offset={20}
      toastOptions={{
        unstyled: true,
        classNames: {
          toast:
            "flex w-full items-start gap-3 rounded-xl border bg-raised px-4 py-3 text-sm text-foreground shadow-overlay",
          title: "font-medium",
          description: "text-muted-foreground",
          icon: "mt-0.5 [&_svg]:size-4 shrink-0",
          success: "[&_[data-icon]]:text-primary",
          error: "[&_[data-icon]]:text-destructive",
          actionButton: "ml-auto shrink-0 font-medium text-primary hover:underline",
        },
      }}
    />
  );
}
