import { ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";

/** An accordion section. The browser's own element, so it also opens when someone searches in the page. */
export function Details({
  summary,
  className,
  summaryClassName,
  children,
  ...props
}: Omit<React.ComponentProps<"details">, "summary"> & { summary: React.ReactNode; summaryClassName?: string }) {
  return (
    <details className={cn("group/details", className)} {...props}>
      <summary
        className={cn(
          "flex min-h-6 items-start gap-2 rounded-md font-medium transition-colors hover:text-primary",
          summaryClassName,
        )}
      >
        <ChevronRight
          aria-hidden
          className="mt-[0.25em] size-4 shrink-0 text-muted-foreground transition-transform group-open/details:rotate-90"
        />
        <span className="min-w-0 flex-1">{summary}</span>
      </summary>
      {children}
    </details>
  );
}
