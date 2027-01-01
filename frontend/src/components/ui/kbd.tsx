import { cn } from "@/lib/utils";

export function Kbd({ keys, className }: { keys: string[]; className?: string }) {
  return (
    <span aria-hidden className={cn("inline-flex gap-1", className)}>
      {keys.map((k) => (
        <kbd
          key={k}
          className="grid h-5 min-w-5 place-items-center rounded border bg-card px-1 font-sans text-[0.6875rem] font-medium text-muted-foreground shadow-[0_1px_0_var(--border)]"
        >
          {k}
        </kbd>
      ))}
    </span>
  );
}
