import { cn } from "@/lib/utils";

export function Skeleton({ className }: { className?: string }) {
  return <span aria-hidden className={cn("skeleton block rounded-md", className)} />;
}

/** Wraps skeletons, and tells screen readers in words what the shapes show to everyone else. */
export function Loading({ className, children }: { className?: string; children: React.ReactNode }) {
  return (
    <div role="status" className={className}>
      <span className="sr-only">Loading…</span>
      {children}
    </div>
  );
}

export function TableSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <Loading className="divide-y rounded-xl border bg-card shadow-card">
      {Array.from({ length: rows }, (_, n) => (
        <div key={n} className="flex items-center gap-4 px-5 py-4">
          <Skeleton className="size-9 rounded-lg" />
          <div className="grid flex-1 gap-2">
            <Skeleton className={cn("h-3.5", ["w-2/5", "w-3/5", "w-1/2"][n % 3])} />
            <Skeleton className="h-3 w-1/4" />
          </div>
          <Skeleton className="h-6 w-20 rounded-full" />
        </div>
      ))}
    </Loading>
  );
}

/** The outline of a page with a heading and some text, for pages that show one thing. */
export function DetailSkeleton() {
  return (
    <Loading className="mx-auto grid w-full max-w-6xl gap-6 px-4 py-8 sm:px-8">
      <div className="grid gap-3">
        <Skeleton className="h-7 w-80 max-w-full" />
        <Skeleton className="h-4 w-52" />
      </div>
      <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
        <Skeleton className="h-72 rounded-xl" />
        <Skeleton className="h-72 rounded-xl" />
      </div>
      <Skeleton className="h-40 rounded-xl" />
    </Loading>
  );
}
